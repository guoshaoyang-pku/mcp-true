#import <AppKit/AppKit.h>
#import <pthread.h>

// NSWorkspace completes on a concurrent queue. Keep that callback in native
// code, and keep this process alive until dispatch is acknowledged.
static pthread_mutex_t replyLock = PTHREAD_MUTEX_INITIALIZER;
__attribute__((noreturn)) static void finish(NSDictionary *value, int code) {
    pthread_mutex_lock(&replyLock);
    NSMutableData *data = [[NSJSONSerialization dataWithJSONObject:value options:0 error:NULL] mutableCopy];
    [data appendBytes:"\n" length:1];
    [[NSFileHandle fileHandleWithStandardOutput] writeData:data];
    exit(code);
}

int main(int argc, const char *argv[]) {
    @autoreleasepool {
        NSURL *url = argc == 2 ? [NSURL URLWithString:[NSString stringWithUTF8String:argv[1]]] : nil;
        if (!url.host || ![@[@"http", @"https"] containsObject:url.scheme.lowercaseString]) {
            finish(@{@"error": @"invalid_url"}, 2);
        }
        NSWorkspace *workspace = NSWorkspace.sharedWorkspace;
        NSURL *applicationURL = [workspace URLForApplicationToOpenURL:url];
        NSString *bundleID = applicationURL ? [NSBundle bundleWithURL:applicationURL].bundleIdentifier : nil;
        if (!bundleID) finish(@{@"error": @"no_default_browser"}, 2);

        NSWorkspaceOpenConfiguration *configuration = [NSWorkspaceOpenConfiguration configuration];
        configuration.activates = NO;
        // A native URL-open may select a tab if the browser is already frontmost.
        // Refuse that case instead of briefly selecting a tab and restoring it.
        if ([workspace.frontmostApplication.bundleIdentifier isEqualToString:bundleID]) {
            finish(@{@"error": @"browser_frontmost", @"browser": bundleID,
                     @"hint": @"Use an existing exact tab, or a verified inactive-tab adapter in this same default browser."}, 2);
        }
        [workspace openURLs:@[url]
          withApplicationAtURL:applicationURL
                 configuration:configuration
             completionHandler:^(NSRunningApplication *application, NSError *error) {
            if (error) finish(@{@"error": @"open_failed", @"browser": bundleID,
                                @"detail": error.localizedDescription}, 2);
            if (![application.bundleIdentifier isEqualToString:bundleID]) {
                finish(@{@"error": @"unconfirmed", @"browser": bundleID,
                         @"hint": @"Inspect the same browser before retrying."}, 2);
            }
            finish(@{@"ok": @YES, @"status": @"requested", @"browser": bundleID,
                     @"request_confirmed": @YES, @"activation_requested": @NO,
                     @"page_load_verified": @NO}, 0);
        }];
        NSDictionary *timeoutReply = @{@"error": @"unconfirmed", @"browser": bundleID,
            @"hint": @"No NSWorkspace acknowledgement. Inspect the same browser before retrying."};
        // Keep a timer source attached even when this CLI has no other run-loop sources.
        [NSTimer scheduledTimerWithTimeInterval:8 repeats:NO block:^(NSTimer *timer) {
            finish(timeoutReply, 2);
        }];
        [[NSRunLoop currentRunLoop] run];
        finish(timeoutReply, 2);
    }
}
