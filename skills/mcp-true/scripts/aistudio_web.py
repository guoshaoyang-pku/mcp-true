#!/usr/bin/env python3
"""AI Studio transport through mcp-true's existing user Chrome UI, never API/OAuth."""
import argparse
import fcntl
import hashlib
import json
import os
import re
from pathlib import Path
import sys
import time
from urllib.parse import urlencode, urlsplit

import aistudio_handoff as receipts
import aistudio_chrome as chrome

DOM = Path(__file__).with_name("aistudio_dom.js").read_text(encoding="utf-8")

def terminal(receipt):
    return receipt.get("status") in {"completed", "blocked_before_input", "blocked_after_input", "provider_rejected"}

def save(root, rid, state):
    chrome.save(root / (rid+".live.json"), state)

def load(root, rid):
    receipts.record_path(root,rid)
    path=root/(rid+".live.json")
    if not path.exists():
        return None
    # Corrupt receipts fail closed, never permit a retry.
    return json.loads(path.read_text(encoding="utf-8"))

def invoke(r, action):
    args = {"marker":r["marker"], "model":r["requested_model"], "thinking":r.get("requested_thinking"), "tool_profile":r.get("tool_profile","none")}
    if action != "observe":
        args.update(expected=r["url"], prompt=r["input"])
    url, result=chrome.tab_js(r["window_id"],r["tab_id"],
            "JSON.stringify((" + DOM + ")(" + json.dumps(action) + "," +
            json.dumps(args,ensure_ascii=True) + "))",timeout=12)
    if not isinstance(result,dict):
        raise RuntimeError("unrecognized Studio DOM response")
    if not url.startswith("https://aistudio.google.com/prompts/"):
        raise RuntimeError("Studio tab navigated away")
    return result

def remember_observation(r, snap):
    r["observed"] = {k:snap.get(k) for k in ("model","thinking","no_key","ultra","tools","stop","response_finished","visibility")}

def native_saved_url(url):
    u=urlsplit(url or "")
    m=re.fullmatch(r"/prompts/([A-Za-z0-9_-]+)",u.path)
    return bool(u.scheme=="https" and u.netloc=="aistudio.google.com" and m and m[1]!="new_chat")

def observe(root, r):
    if terminal(r):
        return r
    snap=invoke(r,"observe")
    remember_observation(r,snap)
    if (r.get("provider_received") and snap.get("unrendered_turns")
            and snap.get("user_matches")==0 and native_saved_url(snap.get("url"))):
        # This is the tab's address, not proof of a matched user turn or completion.
        r["observed_url"] = snap["url"]
        r["readback_blocker"] = "conversation content is not rendered in the owned tab"
    if snap.get("user_matches")==1:
        r.pop("readback_blocker", None)
        r.pop("observed_url", None)
        r["status"]="delivered"
        if r.get("detail","").startswith("Review the selected model"):
            r.pop("detail")
        r["provider_received"]=True
        r["url"]=snap["url"]
        if snap.get("generation_error") == "permission_denied":
            r.update(status="provider_rejected",detail="AI Studio rejected generation: permission denied")
            for key in ("answer","reply_hash","last_reply_change"):
                r.pop(key,None)
        elif (not snap.get("stop") and snap.get("response_finished")
              and native_saved_url(snap.get("url")) and snap.get("answer")):
            fingerprint=hashlib.sha256(snap["answer"].encode("utf-8")).hexdigest()
            now=time.time()
            if r.get("reply_hash")==fingerprint and now-r.get("last_reply_change",now)>=3.0:
                r["status"]="completed"
                r["answer"]=snap["answer"]
            elif r.get("reply_hash")!=fingerprint:
                r["reply_hash"]=fingerprint
                r["last_reply_change"]=now
        else:
            r.pop("reply_hash",None)
            r.pop("last_reply_change",None)
    save(root,r["request_id"],r)
    return r

DEVELOPMENT_TOOLS = {"Code execution", "Grounding with Google Search", "Browse the url context"}

def tools_match(snap, profile):
    tools = snap.get("tools") or []
    actual = {name for name,state in tools if state=="true"}
    return actual == (DEVELOPMENT_TOOLS if profile=="development" else set()) and all(
        state in {"true","false"} for _,state in tools)

def dispatch(root,row,source=None,manual_submit=False,tool_profile="none"):
    rid=row["request_id"]
    with (root/".studio-browser.lock").open("a") as file:
        fcntl.flock(file,fcntl.LOCK_EX)
        prior=load(root,rid)
        if prior is not None:
            return prior
        if not chrome.default_browser_is_chrome():
            return {"request_id":rid,"status":"blocked_before_input","detail":"existing default Chrome required"}
        if source:
            src=load(root,source)
            if not src or src.get("status")!="completed":
                return {"request_id":rid,"status":"blocked_before_input","detail":"no completed owned Studio tab"}
            win,tab,url=src["window_id"],src["tab_id"],src["url"]
            if url != row["target"]:
                return {"request_id":rid,"status":"blocked_before_input","detail":"native prompt URL does not match receipt"}
        else:
            win=chrome.worker_window()
            url=receipts.PLAYGROUND + "?" + urlencode({"model": row["requested_model"]})
            tab=chrome.open_tab(win,url)
        marker="⟦a2a:"+rid+"⟧"
        r={"request_id":rid,"requested_model":row["requested_model"],"url":url,
           "window_id":win,"tab_id":tab,"marker":marker,"input":marker+"\n"+row["prompt"],
           "status":"opened","provider_received":False}
        if tool_profile != "none":
            r["tool_profile"] = tool_profile
        if row["requested_model"] == "gemini-4-neon":
            r["requested_thinking"]="Extra High"
        save(root,rid,r)
        deadline=time.monotonic()+12
        snap={}
        while time.monotonic()<deadline:
            snap=invoke(r,"observe")
            remember_observation(r,snap)
            if snap.get("dialogs") or (snap.get("key_control") and not snap.get("no_key")) or (snap.get("editor") and snap.get("no_key")
                and snap.get("ultra") and (not r.get("requested_thinking")
                or snap.get("thinking_control") or snap.get("thinking"))):
                break
            time.sleep(.4)
        if snap.get("dialogs") or not snap.get("editor") or not snap.get("no_key") or not snap.get("ultra"):
            r.update(status="blocked_before_input",detail="no-key Ultra Playground not verified")
            save(root,rid,r)
            return r
        if not tools_match(snap,tool_profile):
            cfg=invoke(r,"configure_tools")
            if not cfg.get("requested"):
                r.update(status="blocked_before_input",detail=cfg.get("error","tools unavailable"))
                save(root,rid,r)
                return r
            deadline=time.monotonic()+5
            while time.monotonic()<deadline:
                new=invoke(r,"observe")
                remember_observation(r,new)
                if new.get("tools") and tools_match(new,tool_profile):
                    break
                time.sleep(.2)
        if r.get("requested_thinking") and snap.get("thinking") != r["requested_thinking"]:
            opened=invoke(r,"open_thinking")
            selected=opened
            if opened.get("requested"):
                deadline=time.monotonic()+5
                while time.monotonic()<deadline:
                    selected=invoke(r,"select_thinking")
                    if selected.get("error")!="thinking_option_pending":
                        break
                    time.sleep(.15)
            if selected.get("requested"):
                deadline=time.monotonic()+5
                while time.monotonic()<deadline:
                    snap=invoke(r,"observe")
                    remember_observation(r,snap)
                    if snap.get("thinking")==r["requested_thinking"]:
                        break
                    time.sleep(.15)
            if not selected.get("requested") or snap.get("thinking") != r["requested_thinking"]:
                r.update(status="blocked_before_input",detail="Neon Extra High was not verified")
                save(root,rid,r)
                return r
        # Once staging begins, no re-dispatch on a retry, even if the browser disconnects.
        r.update(status="staging")
        save(root,rid,r)
        prep=invoke(r,"prepare")
        if not prep.get("staged"):
            r.update(status="blocked_before_input",detail=prep.get("error","could not prepare"))
            save(root,rid,r)
            return r
        if manual_submit:
            r.update(status="awaiting_user_run",detail="Review the selected model and no API key, then click Run in AI Studio.")
            save(root,rid,r)
            return r
        r.update(status="submit_unconfirmed")
        save(root,rid,r)
        res=invoke(r,"submit")
        if not res.get("clicked"):
            r.update(status="blocked_after_input",detail=res.get("error","not submitted"))
            save(root,rid,r)
        return r

def report(r):
    return {k:v for k,v in r.items() if k not in {"input","marker","window_id","tab_id","reply_hash","last_reply_change"}}

def main(argv=None):
    p=argparse.ArgumentParser()
    p.add_argument("action",choices=("new","send","status","read"))
    p.add_argument("--request-id",required=True)
    p.add_argument("--url")
    p.add_argument("--source")
    p.add_argument("--model",default="gemini-4-neon")
    p.add_argument("--connector",default="none")
    p.add_argument("--tools",choices=("none","development"),default="none")
    p.add_argument("--manual-submit",action="store_true")
    p.add_argument("--wait",type=int,default=20)
    a=p.parse_args(argv)
    root=receipts.state_dir()
    try:
        if a.connector!="none":
            raise ValueError("Studio Playground has no verified Desktop Commander transport")
        if a.action in {"new","send"}:
            if a.action=="send" and (not a.url or not a.source):
                raise ValueError("send requires the exact native URL and a completed source receipt")
            if a.action=="new" and (a.url or a.source):
                raise ValueError("new cannot send to an existing tab")
            if a.source:
                receipts.record_path(root,a.source)
            row=receipts.stage(root,a.request_id,sys.stdin.read(receipts.MAX_PROMPT+1),a.model,a.url)
            r=dispatch(root,row,a.source,manual_submit=a.manual_submit,tool_profile=a.tools)
        else:
            r=load(root,a.request_id)
            if r is None:
                row=json.loads(receipts.record_path(root,a.request_id).read_text(encoding="utf-8"))
                r=receipts.public(row,a.action=="read")
        if r.get("tab_id") and not terminal(r) and not (a.action in {"new","send"} and r.get("status")=="awaiting_user_run"):
            deadline=time.monotonic()+max(0,min(90,a.wait))
            while True:
                try:
                    r=observe(root,r)
                except RuntimeError as e:
                    r["detail"]=str(e)[:180]
                    break
                if terminal(r) or time.monotonic()>=deadline:
                    break
                time.sleep(.5)
        clean=report(r)
        if a.action=="status":
            clean.pop("answer",None)
        print(json.dumps(clean,ensure_ascii=False))
        return 0 if r.get("provider_received") and r.get("status") != "provider_rejected" else 4
    except (RuntimeError,OSError,ValueError) as e:
        print(json.dumps({"request_id":a.request_id,"status":"inspect_receipt_before_retry",
               "detail":str(e)[:160] if isinstance(e,(ValueError,RuntimeError)) else type(e).__name__},ensure_ascii=False))
        return 4

if __name__=="__main__":
    raise SystemExit(main())
