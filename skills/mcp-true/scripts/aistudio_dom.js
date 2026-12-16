(action, args) => {
  const origin = "https://aistudio.google.com";
  if (location.origin !== origin || !/^\/prompts\/[A-Za-z0-9_-]+$/.test(location.pathname))
    return {error:"wrong_page"};
  const one = (root, q) => {const all=root.querySelectorAll(q); return all.length===1?all[0]:null;};
  const norm = x => (x||"").replace(/\s+/g," ").trim();
  const box = one(document,"ms-prompt-box");
  const key = box && one(box,"ms-paid-api-key-button button");
  const input = box && one(box,'textarea[aria-label="Enter a prompt"]');
  const run = box && one(box,"ms-run-button button");
  const card = one(document,"ms-model-selector button.model-selector-card");
  const badge = one(document,"ms-account-switcher button .navbar-badge");
  const thinking = one(document, '[role="combobox"][aria-label="Thinking Level"]');
  const visibleLabel = n => norm(n?.innerText || n?.textContent).replace(/\s*expand_more$/i,"").trim();
  const evidence = {url:location.href, visibility:document.visibilityState, thinking:visibleLabel(thinking),
    thinking_control:!!thinking, thinking_open:thinking?.getAttribute("aria-expanded")==="true",
    key_control:!!key, no_key:key?.getAttribute("aria-label")==="No API key selected",
    ultra:norm(badge?.textContent).toLowerCase()==="ultra",
    model:((card?.textContent||"").match(/gemini-4-(?:hydrogen|neon|carbon)(?![-0-9])/i)||[])[0]?.toLowerCase()||null,
    editor:!!input, ready:!!run && !run.disabled && /^\s*Run\b/i.test(run.textContent),
    dialogs:!!document.querySelector('[role="dialog"][aria-modal="true"], mat-dialog-container'),
    tools:[...document.querySelectorAll("ms-run-settings button[role=switch]")].map(b=>[b.getAttribute("aria-label"),b.getAttribute("aria-checked")]),
    stop:!!box && [...box.querySelectorAll("button")].some(b=>!b.disabled && [b.getAttribute("aria-label"),b.getAttribute("title"),b.textContent].some(x=>/^(stop(?: generating| response)?|停止(?:生成|回答)?)$/i.test(norm(x)))),
  };
  let users=[...document.querySelectorAll("ms-chat-turn.user-turn")];
  const match=users.filter(u=>norm(u.querySelector(".user-prompt-container .turn-content")?.textContent).startsWith(args.marker));
  function answerText(n) {
    if (!n) return null;
    if (!n.querySelector("ms-code-block")) return (n.innerText || n.textContent || "").trim();
    const extract = el => {
      if (el.nodeType === Node.TEXT_NODE) return el.textContent;
      if (el.nodeType !== Node.ELEMENT_NODE) return "";
      if (el.matches("ms-code-block")) {
        const code = el.querySelector("pre code, pre, code");
        if (!code) return el.innerText || "";
        const raw = code.textContent;
        const language = (code.className.match(/(?:^|\s)language-([\w+-]+)/) || [])[1] || "";
        const fence = "`".repeat(Math.max(3, ...[...raw.matchAll(/`+/g)].map(m => m[0].length + 1)));
        return "\n\n" + fence + language + "\n" + raw + (raw.endsWith("\n") ? "" : "\n") + fence + "\n\n";
      }
      if (!el.querySelector("ms-code-block")) return el.innerText || el.textContent || "";
      return [...el.childNodes].map(extract).join("");
    };
    return extract(n).trim();
  }
  if(action==="observe"){
    let answer=null, generation_error=null, response_finished=false;
    const denied = x => /failed to generate content:\s*permission denied|^permission denied(?:[.!]|$)|权限遭拒。请检查您的帐号权限和项目设置|权限遭拒。请检查您的账号权限和项目设置/i.test(norm(x));
    if(match.length===1){
      const exchange=match[0].closest(".chat-turn-exchange");
      // The thought activity and the final answer are separate agent turns.
      const agentTurn=exchange?.querySelector("ms-chat-turn.agent-turn:not(.thought-activity-host)");
      const text=agentTurn?.querySelector(".model-prompt-container .turn-content .markdown-wrapper");
      answer=answerText(text);
      const actionButtons=[...(agentTurn?.querySelectorAll("button")||[])];
      response_finished=actionButtons.some(b=>!b.disabled && b.getClientRects().length>0 &&
        [b.getAttribute("aria-label"),b.getAttribute("title"),b.textContent].some(x=>/^(?:good response|bad response|thumbs up|thumbs down|regenerate(?: response)?|好评|差评|重新生成)$/i.test(norm(x))));
      const notices=[...document.querySelectorAll('[role="alert"], mat-snack-bar-container')];
      if(denied(agentTurn?.innerText) || notices.some(n => n.getClientRects().length > 0 && denied(n.innerText))){
        generation_error="permission_denied";
        answer=null;
      }
    }
    return {...evidence, user_matches:match.length, answer, generation_error, response_finished,
      unrendered_turns: users.some(u => {
        const content=u.querySelector(".user-prompt-container .turn-content");
        return !!content && !norm(content.textContent);
      })};
  }
  if(location.href!==args.expected) return {error:"tab_changed"};
  if(!evidence.no_key || !evidence.ultra) return {error:"subscription_not_verified"};
  if(evidence.model!==args.model) return {error:"model_mismatch", current:evidence.model};
  if(!input || !run || evidence.dialogs || evidence.stop || match.length) return {error:"composer_unavailable"};
  if(action==="open_thinking"){
    if(!thinking || input.value.trim())return {error:"thinking_control_unavailable"};
    if(thinking.getAttribute("aria-expanded")!=="true")thinking.click();
    return {requested:true};
  }
  if(action==="select_thinking"){
    const panel=document.getElementById(thinking?.getAttribute("aria-controls") || "");
    const options=[...(panel||document).querySelectorAll('[role="option"]')].filter(n=>n.getClientRects().length>0 && visibleLabel(n)===args.thinking);
    if(!thinking || options.length>1 || (options.length===1 && options[0].getAttribute("aria-disabled")==="true"))
      return {error:"thinking_option_unavailable"};
    if(thinking.getAttribute("aria-expanded")!=="true" || options.length===0)return {error:"thinking_option_pending"};
    options[0].click();
    return {requested:true};
  }
  if(args.thinking && evidence.thinking!==args.thinking && action!=="configure_tools")return {error:"thinking_mismatch"};
  const switches=[...document.querySelectorAll("ms-run-settings button[role=switch]")];
  const allowed=["Code execution","Grounding with Google Search","Browse the url context"];
  const wanted=args.tool_profile==="development"?allowed:[];
  const required=args.tool_profile==="development"?allowed:allowed.slice(0,2);
  if(!required.every(label=>switches.filter(b=>b.getAttribute("aria-label")===label).length===1))
    return {error:"tool_state_unknown"};
  const enabled = b => b.getAttribute("aria-checked");
  const expected = b => wanted.includes(b.getAttribute("aria-label")) ? "true" : "false";
  const toolsMatch = () => switches.every(b=>enabled(b)===expected(b));
  if(action==="configure_tools"){
    if(input.value.trim())return {error:"existing_draft"};
    const changes=switches.filter(b=>enabled(b)!==expected(b));
    if(changes.some(b=>!allowed.includes(b.getAttribute("aria-label")) || b.disabled || !["true","false"].includes(enabled(b))))
      return {error:"tool_state_unknown"};
    for(const b of changes)b.click();
    return {requested:true};
  }
  if(action==="prepare"){
    if(input.value.trim())return {error:"existing_draft"};
    if(!toolsMatch())return {error:"tool_profile_not_verified"};
    Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype,"value").set.call(input,args.prompt);
    input.dispatchEvent(new Event("input",{bubbles:true}));
    return {staged:true};
  }
  if(action==="submit"){
    if(!toolsMatch())return {error:"tool_profile_not_verified"};
    if(input.value!==args.prompt || !evidence.ready)return {error:"draft_or_run_changed"};
    run.click();
    return {clicked:true};
  }
  return {error:"unsupported_action"};
}
