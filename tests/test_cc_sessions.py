"""Behavioral regression checks for local Claude session reads and reply cursors.

All conversations here are synthetic. No real Claude installation, model,
credentials, running agent or UI is used by these tests.
"""
import importlib.util
import json
import os
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch


HERE = Path(__file__).resolve().parent
SOURCE = HERE / "cc_sessions.py"
if not SOURCE.is_file():
    SOURCE = HERE.parent / "skills" / "mcp-true" / "scripts" / "cc_sessions.py"
SPEC = importlib.util.spec_from_file_location("mcp_true_cc_sessions_test", SOURCE)
cc = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = cc
SPEC.loader.exec_module(cc)


NATIVE_A = "10000000-0000-4000-8000-000000000001"
NATIVE_B = "10000000-0000-4000-8000-000000000002"
NATIVE_C = "10000000-0000-4000-8000-000000000003"
DESKTOP_A = "local_20000000-0000-4000-8000-000000000001"
DESKTOP_B = "local_20000000-0000-4000-8000-000000000002"
MESSAGE_A = "30000000-0000-4000-8000-000000000001"
MESSAGE_B = "30000000-0000-4000-8000-000000000002"
MESSAGE_C = "30000000-0000-4000-8000-000000000003"


def assistant(message_id, text, native=NATIVE_A, timestamp=None):
    # Native logs use ISO timestamps. A default future value keeps synthetic
    # appended records unambiguously newer than the subscription cutoff.
    return {
        "type": "assistant",
        "uuid": message_id,
        "parentUuid": None,
        "sessionId": native,
        "timestamp": timestamp or "2099-01-01T00:00:00.000Z",
        "message": {
            "id": "msg_" + message_id,
            "role": "assistant",
            "type": "message",
            "content": [{"type": "text", "text": text}],
            "stop_reason": "end_turn",
        },
    }


def sdk_message(record):
    return SimpleNamespace(
        uuid=record["uuid"],
        type=record["type"],
        session_id=record["sessionId"],
        message=record["message"],
    )


class FakeSDK:
    """SDK history is supplied independently of append-stream fixtures."""

    def __init__(self):
        self.infos = []
        self.histories = {}
        self.read_calls = []

    def add(self, session_id, summary="SDK 自动标题", cwd="/synthetic/project", messages=()):
        info = SimpleNamespace(
            session_id=session_id,
            summary=summary,
            custom_title=None,
            first_prompt="synthetic first prompt",
            cwd=cwd,
            git_branch="synthetic",
            created_at=1700000000000,
            last_modified=1700000001000,
            file_size=100,
        )
        self.infos.append(info)
        self.histories[session_id] = list(messages)

    def list_sessions(self, directory=None, limit=None, offset=0, include_worktrees=True):
        entries = self.infos
        if directory is not None:
            entries = [entry for entry in entries if entry.cwd == str(directory)]
        return entries[offset:] if limit is None else entries[offset:offset + limit]

    def get_session_messages(self, session_id, directory=None, limit=None, offset=0):
        self.read_calls.append((session_id, offset, limit, directory))
        messages = self.histories.get(session_id, [])
        return messages[offset:] if limit is None else messages[offset:offset + limit]


class ClaudeSessionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.config = self.root / "claude"
        self.desktop = self.root / "desktop"
        self.state = self.root / "state"
        self.project = self.config / "projects" / "-synthetic-project"
        self.project.mkdir(parents=True)
        self.metadata = self.desktop / "org" / "account"
        self.metadata.mkdir(parents=True)
        self.sdk = FakeSDK()

    def service(self):
        return cc.CCSessions(
            config_dir=self.config,
            desktop_dir=self.desktop,
            state_dir=self.state,
            sdk=self.sdk,
        )

    def transcript(self, native=NATIVE_A, records=(), project=None):
        directory = project or self.project
        directory.mkdir(parents=True, exist_ok=True)
        target = directory / (native + ".jsonl")
        target.write_text("".join(json.dumps(row, ensure_ascii=False) + "\n" for row in records))
        return target

    def append(self, path, *records):
        with path.open("ab") as handle:
            for record in records:
                handle.write((json.dumps(record, ensure_ascii=False) + "\n").encode("utf-8"))

    def desktop_record(self, desktop=DESKTOP_A, native=NATIVE_A, **extra):
        value = {
            "sessionId": desktop,
            "cliSessionId": native,
            "title": "用户原文标题：方案 B",
            "titleSource": "user",
            "cwd": "/synthetic/project",
            "originCwd": "/synthetic/project",
            "createdAt": 1700000000000,
            "lastActivityAt": 1700000010000,
            "isArchived": False,
            "priorCliSessionIds": [],
            "rewindEdges": [],
        }
        value.update(extra)
        path = self.metadata / (desktop + ".json")
        path.write_text(json.dumps(value, ensure_ascii=False))
        return path

    def basic(self, records=()):
        path = self.transcript(records=records)
        self.sdk.add(NATIVE_A, messages=[sdk_message(row) for row in records if row.get("type") in ("user", "assistant")])
        return self.service(), path

    @staticmethod
    def replies(page):
        return [event for event in page["events"] if event["type"] in ("reply", "reply_updated")]

    def test_desktop_titles_are_exact_and_internal_metadata_is_not_returned(self):
        self.transcript()
        self.sdk.add(NATIVE_A, summary="different SDK summary")
        self.desktop_record(
            remoteMcpServersConfig={"private": "NEVER_EXPOSE_MCP_CONFIG"},
            promptAppendSnapshot="NEVER_EXPOSE_INTERNAL_PROMPT",
            toolSurfaceSnapshot={"secret": "NEVER_EXPOSE_TOOL_SNAPSHOT"},
        )
        (self.metadata / "scheduled-tasks.json").write_text('{"tasks": []}')
        result = self.service().list_sessions()
        rows = result["sessions"]
        desktop = next(row for row in rows if row["session_id"] == DESKTOP_A)
        self.assertEqual(desktop["title"], "用户原文标题：方案 B")
        self.assertEqual(desktop["native_session_id"], NATIVE_A)
        self.assertFalse(any(row["session_id"] == NATIVE_A for row in rows))
        self.assertNotIn("NEVER_EXPOSE", json.dumps(result))

    def test_sdk_history_is_bound_to_current_or_explicit_prior_native_session(self):
        for native in (NATIVE_A, NATIVE_B, NATIVE_C):
            self.transcript(native)
        self.sdk.add(NATIVE_A, messages=[sdk_message(assistant(MESSAGE_A, "current"))])
        self.sdk.add(NATIVE_B, messages=[sdk_message(assistant(MESSAGE_B, "prior", NATIVE_B))])
        self.sdk.add(NATIVE_C, messages=[sdk_message(assistant(MESSAGE_C, "different worker", NATIVE_C))])
        self.desktop_record(priorCliSessionIds=[NATIVE_B])
        service = self.service()
        result = service.read_session(DESKTOP_A)
        self.assertEqual(result["native_session_id"], NATIVE_A)
        self.assertEqual(result["messages"][0]["text"], "current")
        self.assertEqual(self.sdk.read_calls[-1][0], NATIVE_A)
        self.assertIn(NATIVE_B, [segment["native_session_id"] for segment in result["segments"]])
        prior = service.read_session(DESKTOP_A, native_session_id=NATIVE_B)
        self.assertEqual(prior["messages"][0]["text"], "prior")
        with self.assertRaises(cc.CCError):
            service.read_session(DESKTOP_A, native_session_id=NATIVE_C)
        self.assertNotEqual(self.sdk.read_calls[-1][0], NATIVE_C)

    def test_history_pagination_does_not_duplicate_the_page_boundary(self):
        records = [assistant(MESSAGE_A, "first"), assistant(MESSAGE_B, "second")]
        service, _ = self.basic(records)
        first = service.read_session(NATIVE_A, limit=1)
        self.assertEqual([m["uuid"] for m in first["messages"]], [MESSAGE_A])
        self.assertTrue(first["has_more"])
        second = service.read_session(NATIVE_A, offset=first["next_offset"], limit=1)
        self.assertEqual([m["uuid"] for m in second["messages"]], [MESSAGE_B])
        self.assertFalse(second["has_more"])

    def test_from_now_skips_history_and_reads_only_new_visible_replies(self):
        old = assistant(MESSAGE_A, "old", timestamp="2000-01-01T00:00:00Z")
        service, path = self.basic([old])
        sub = service.subscribe(NATIVE_A)
        self.assertEqual(self.replies(service.poll(sub["subscription_id"])), [])
        self.append(path,
                    {"type": "api-request-blob", "body": "NEVER_EXPOSE_API_SNAPSHOT"},
                    {"type": "user", "uuid": MESSAGE_B, "sessionId": NATIVE_A,
                     "message": {"role": "user", "content": "new user input"}},
                    assistant(MESSAGE_C, "new reply"))
        page = service.poll(sub["subscription_id"])
        self.assertEqual([e["message"]["uuid"] for e in self.replies(page)], [MESSAGE_C])
        self.assertNotIn("NEVER_EXPOSE", json.dumps(page))
        self.assertEqual(self.sdk.read_calls, [], "subscriptions must not repeatedly parse whole SDK histories")

    def test_meta_sidechain_and_team_assistants_do_not_hide_next_visible_reply(self):
        service, path = self.basic()
        sub = service.subscribe(NATIVE_A)
        visible_id = "30000000-0000-4000-8000-000000000004"
        self.append(
            path,
            dict(assistant(MESSAGE_A, "NEVER_EXPOSE_META_REPLY"), isMeta=True),
            dict(assistant(MESSAGE_B, "NEVER_EXPOSE_SIDECHAIN_REPLY"), isSidechain=True),
            dict(assistant(MESSAGE_C, "NEVER_EXPOSE_TEAM_REPLY"), teamName="synthetic-team"),
            dict(assistant(visible_id, "normal visible reply"),
                 isMeta=False, isSidechain=False, teamName=None),
        )
        page = service.poll(sub["subscription_id"])
        replies = self.replies(page)
        self.assertEqual([event["message"]["uuid"] for event in replies], [visible_id])
        self.assertEqual(replies[0]["message"]["text"], "normal visible reply")
        self.assertNotIn("NEVER_EXPOSE", json.dumps(page))

    def test_partial_utf8_record_is_not_consumed_until_newline(self):
        service, path = self.basic()
        sub = service.subscribe(NATIVE_A)
        record = (json.dumps(assistant(MESSAGE_A, "回复完成 ✓"), ensure_ascii=False) + "\n").encode("utf-8")
        split = record.index("回".encode("utf-8")) + 1
        with path.open("ab") as handle:
            handle.write(record[:split])
        pending = service.poll(sub["subscription_id"])
        self.assertEqual(self.replies(pending), [])
        with path.open("ab") as handle:
            handle.write(record[split:])
        page = service.poll(sub["subscription_id"], after=pending["next_after"])
        self.assertEqual([event["message"]["text"] for event in self.replies(page)], ["回复完成 ✓"])

    def test_subscribe_during_an_incomplete_record_preserves_that_record(self):
        record = (json.dumps(assistant(MESSAGE_A, "finished after subscribe", timestamp="2000-01-01T00:00:00Z")) + "\n").encode()
        service, path = self.basic()
        path.write_bytes(record[:40])
        sub = service.subscribe(NATIVE_A)
        with path.open("ab") as handle:
            handle.write(record[40:])
        page = service.poll(sub["subscription_id"])
        self.assertEqual([event["message"]["uuid"] for event in self.replies(page)], [MESSAGE_A])

    def test_replayed_cursor_and_process_restart_preserve_delivery(self):
        service, path = self.basic()
        sub = service.subscribe(NATIVE_A)
        self.append(path, assistant(MESSAGE_A, "one"), assistant(MESSAGE_B, "two"), assistant(MESSAGE_C, "three"))
        first = service.poll(sub["subscription_id"], limit=1)
        replay = service.poll(sub["subscription_id"], limit=1)
        self.assertEqual(first["events"], replay["events"])
        restarted = self.service()
        remaining = restarted.poll(sub["subscription_id"], after=first["next_after"])
        ids = [event["message"]["uuid"] for event in self.replies(first) + self.replies(remaining)]
        self.assertEqual(ids, [MESSAGE_A, MESSAGE_B, MESSAGE_C])
        self.assertEqual(restarted.poll(sub["subscription_id"], after=remaining["next_after"])["events"], [])

    def test_duplicate_record_and_updated_content_have_distinct_behavior(self):
        service, path = self.basic()
        sub = service.subscribe(NATIVE_A)
        first_record = assistant(MESSAGE_A, "initial")
        self.append(path, first_record)
        first = service.poll(sub["subscription_id"])
        self.append(path, first_record)
        duplicate = service.poll(sub["subscription_id"], after=first["next_after"])
        self.assertEqual(self.replies(duplicate), [])
        self.append(path, assistant(MESSAGE_A, "updated"))
        update = service.poll(sub["subscription_id"], after=duplicate["next_after"])
        events = self.replies(update)
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["type"], "reply_updated")
        self.assertEqual(events[0]["message"]["text"], "updated")
        self.assertNotEqual(events[0]["event_id"], self.replies(first)[0]["event_id"])

    def test_desktop_rollover_follows_identity_without_replaying_cloned_history(self):
        service, old_path = self.basic()
        self.desktop_record()
        sub = service.subscribe(DESKTOP_A)
        old_reply = assistant(MESSAGE_A, "already observed")
        self.append(old_path, old_reply)
        first = service.poll(sub["subscription_id"])
        cloned_reply = dict(old_reply, sessionId=NATIVE_B)
        self.transcript(NATIVE_B, [cloned_reply, assistant(MESSAGE_B, "new native reply", NATIVE_B)])
        self.sdk.add(NATIVE_B)
        self.desktop_record(native=NATIVE_B, priorCliSessionIds=[NATIVE_A],
                            rewindEdges=[{"parent": NATIVE_A, "child": NATIVE_B, "forkPoint": MESSAGE_A}])
        switched = service.poll(sub["subscription_id"], after=first["next_after"])
        self.assertIn("session_changed", [event["type"] for event in switched["events"]])
        self.assertEqual([event["message"]["uuid"] for event in self.replies(switched)], [MESSAGE_B])
        self.assertEqual(self.replies(switched)[0]["native_session_id"], NATIVE_B)

    def test_replacement_and_truncation_reset_source_without_losing_new_replies(self):
        service, path = self.basic([assistant(MESSAGE_A, "baseline")])
        sub = service.subscribe(NATIVE_A)
        replacement = path.with_suffix(".new")
        replacement.write_text(json.dumps(assistant(MESSAGE_B, "replacement reply")) + "\n")
        os.replace(replacement, path)
        changed = service.poll(sub["subscription_id"])
        self.assertIn("source_reset", [event["type"] for event in changed["events"]])
        self.assertEqual([event["message"]["uuid"] for event in self.replies(changed)], [MESSAGE_B])
        path.write_bytes(b"")
        truncated = service.poll(sub["subscription_id"], after=changed["next_after"])
        self.assertIn("source_reset", [event["type"] for event in truncated["events"]])
        self.append(path, assistant(MESSAGE_C, "after truncation"))
        later = service.poll(sub["subscription_id"], after=truncated["next_after"])
        self.assertEqual([event["message"]["uuid"] for event in self.replies(later)], [MESSAGE_C])

    def test_in_place_rewrite_after_read_cannot_commit_a_mixed_checkpoint(self):
        baseline = assistant(MESSAGE_A, "history: before", timestamp="2000-01-01T00:00:00Z")
        self.sdk.add(NATIVE_A)
        for suffix in ("", " with more content"):
            with self.subTest(replacement="same size" if not suffix else "longer"):
                path = self.transcript(records=[baseline])
                service = cc.CCSessions(
                    config_dir=self.config, desktop_dir=self.desktop,
                    state_dir=self.state / ("equal" if not suffix else "longer"), sdk=self.sdk,
                )
                sub = service.subscribe(NATIVE_A)
                self.append(path, assistant(MESSAGE_B, "old reply"))
                before = path.stat()
                replacement = (
                    json.dumps(assistant(MESSAGE_A, "history: after!", timestamp="2000-01-01T00:00:00Z")) + "\n" +
                    json.dumps(assistant(MESSAGE_C, "new reply" + suffix)) + "\n"
                ).encode()
                self.assertEqual(len(replacement), before.st_size + len(suffix))
                fingerprint = service._fingerprint
                rewritten = False

                def rewrite_before_final_fingerprint(target, offset, prefix_len=None):
                    nonlocal rewritten
                    if not rewritten and offset == before.st_size and prefix_len is None:
                        # The old bytes have already been read and journaled.
                        # Rewrite the same inode before its checkpoint is saved.
                        with path.open("r+b") as handle:
                            handle.write(replacement)
                            handle.truncate()
                        os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns + 1_000_000_000))
                        self.assertEqual(path.stat().st_ino, before.st_ino)
                        rewritten = True
                    return fingerprint(target, offset, prefix_len)

                with patch.object(service, "_fingerprint", side_effect=rewrite_before_final_fingerprint):
                    first = service.poll(sub["subscription_id"])
                self.assertTrue(rewritten, "the fixture must rewrite between reading and checkpointing")
                self.assertEqual([event["message"]["uuid"] for event in self.replies(first)], [MESSAGE_B])
                second = service.poll(sub["subscription_id"], after=first["next_after"])
                self.assertIn("source_reset", [event["type"] for event in second["events"]])
                self.assertEqual([event["message"]["uuid"] for event in self.replies(second)], [MESSAGE_C])
                self.assertEqual(self.replies(second)[0]["message"]["text"], "new reply" + suffix)

    def test_state_directory_cannot_be_reused_for_different_conversation_sources(self):
        service, _ = self.basic()
        sub = service.subscribe(NATIVE_A)
        for changed in ("config_dir", "desktop_dir"):
            with self.subTest(changed=changed):
                sources = {"config_dir": self.config, "desktop_dir": self.desktop}
                sources[changed] = self.root / ("different-" + changed)
                with self.assertRaises(cc.CCError) as mismatch:
                    other = cc.CCSessions(**sources, state_dir=self.state, sdk=self.sdk)
                    other.subscriptions()
                self.assertEqual(mismatch.exception.code, "state_source_mismatch")
        self.assertEqual(service.poll(sub["subscription_id"])["session_id"], NATIVE_A)

    def test_rollover_history_cutoff_survives_multiple_bounded_scans(self):
        service, _ = self.basic()
        self.desktop_record()
        sub = service.subscribe(DESKTOP_A)
        self.transcript(NATIVE_B, [
            assistant(MESSAGE_A, "old first batch", NATIVE_B, "2000-01-01T00:00:00Z"),
            assistant(MESSAGE_B, "old second batch", NATIVE_B, "2000-01-01T00:00:01Z"),
            assistant(MESSAGE_C, "new reply", NATIVE_B),
        ])
        self.sdk.add(NATIVE_B)
        self.desktop_record(native=NATIVE_B, priorCliSessionIds=[NATIVE_A])
        replies, after = [], 0
        # A large real transcript can span many scan batches. Shrink the byte
        # budget so this case exercises that boundary without a huge fixture.
        with patch.object(cc, "SCAN_BYTES", 1):
            for _ in range(8):
                page = service.poll(sub["subscription_id"], after=after)
                replies.extend(self.replies(page))
                after = page["next_after"]
                if not page["source_has_more"]:
                    break
            else:
                self.fail("bounded scanning did not reach the transcript end")
        self.assertEqual([event["message"]["uuid"] for event in replies], [MESSAGE_C])

    def test_missing_and_ambiguous_transcripts_are_explicit(self):
        self.sdk.add(NATIVE_A)
        service = self.service()
        with self.assertRaises(cc.CCError) as missing:
            service.read_session(NATIVE_A)
        self.assertEqual(missing.exception.code, "transcript_unavailable")
        self.transcript()
        self.transcript(project=self.config / "projects" / "-other-project")
        with self.assertRaises(cc.CCError) as ambiguous:
            service.read_session(NATIVE_A)
        self.assertEqual(ambiguous.exception.code, "ambiguous_transcript")
        self.assertEqual(self.sdk.read_calls, [])

    def test_malformed_complete_record_does_not_block_following_reply(self):
        service, path = self.basic()
        sub = service.subscribe(NATIVE_A)
        with path.open("ab") as handle:
            handle.write(b'{"type": broken}\n')
        self.append(path, assistant(MESSAGE_A, "after bad record"))
        page = service.poll(sub["subscription_id"])
        self.assertIn("invalid_record", [event["type"] for event in page["events"]])
        self.assertEqual([event["message"]["uuid"] for event in self.replies(page)], [MESSAGE_A])

    def test_subscription_identity_retry_and_unsubscribe_do_not_mutate_conversation(self):
        service, path = self.basic([assistant(MESSAGE_A, "baseline")])
        metadata = self.desktop_record()
        before = path.read_bytes()
        identifier = "40000000-0000-4000-8000-000000000001"
        first = service.subscribe(DESKTOP_A, subscription_id=identifier)
        retried = service.subscribe(DESKTOP_A, subscription_id=identifier)
        self.assertEqual(first["subscription_id"], retried["subscription_id"])
        unavailable_path = path.with_suffix(".unavailable")
        unavailable_metadata = metadata.with_suffix(".unavailable")
        path.rename(unavailable_path)
        metadata.rename(unavailable_metadata)
        try:
            recovered = service.subscribe(DESKTOP_A, subscription_id=identifier)
            self.assertEqual(recovered, first, "retry must recover a saved subscription even while its source is absent")
        finally:
            unavailable_path.rename(path)
            unavailable_metadata.rename(metadata)
        with self.assertRaises(cc.CCError):
            service.subscribe(DESKTOP_A, from_now=False, subscription_id=identifier)
        self.assertEqual(path.read_bytes(), before)
        service.unsubscribe(identifier)
        self.append(path, assistant(MESSAGE_B, "after unsubscribe"))
        page = service.poll(identifier)
        self.assertFalse(page["active"])
        self.assertEqual(self.replies(page), [])


if __name__ == "__main__":
    unittest.main()
