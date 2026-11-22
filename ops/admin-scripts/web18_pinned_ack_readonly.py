"""WEB-18: verify the known test ACK in one disposable pinned project tab.

The only new tab is closed in finally. Never Send, type, click, change models,
access cookies/profile/secrets, or print any raw private conversation text/URL.
If cleanup is uncertain, stop: do not repeat an owner-browser operation.
"""

from __future__ import annotations

import importlib.util
import json
import os
from pathlib import Path
import re
import subprocess


HERE = Path(__file__).resolve().parent
ROOT = Path("/opt/ai-agent-engine")
EXPECTED = "0e04af007375d82daf8f7d3b36c71abb0c784e0b"
RUNTIME_SOURCE = "cd5d47a3428f0d4da3c0ed2b45b7a95d95ecd40d"
PROJECT_ID = "g-p-6afb16c6a7e4819188b93bda33bccf59"
PIN_SHA256 = "e4ac86920ecaa44153cb0af2f97da3632dd2288f2422e0b68d97aae0d57f7432"
CHILD_BOOLS = frozenset({
    "one_context", "originals_exact", "drafts_before", "unique_pinned_title",
    "temporary_created", "temporary_navigated", "url_stayed_pinned",
    "main_visible", "known_prompt_visible", "user_role_visible",
    "separate_ack_visible", "assistant_role_visible", "temporary_closed", "originals_preserved",
    "drafts_after", "shapes_preserved", "urls_preserved",
    "content_wait_met", "document_ready", "main_prompt_present",
    "body_prompt_present", "challenge_title_visible",
    "same_chat_final", "url_stable_for_read",
    "structure_safely_observed", "prompt_before_ack", "same_turn_container",
    "role_match_safely_evaluated", "prompt_role_proven", "ack_role_proven",
    "message_pair_verified",
    "semantic_safely_observed", "boundary_safely_observed",
    "boundary_proven", "branches_separate", "semantic_label_pair",
    "region_exclusive_candidate",
})
CHILD_COUNTS = frozenset({"before_pages", "after_pages", "pinned_candidates",
                          "prompt_text_nodes", "standalone_ack_nodes",
                          "main_chars", "body_chars", "main_marker_occurrences",
                          "body_marker_occurrences", "user_role_count",
                          "assistant_role_count", "common_child_count",
                          "prompt_branch_depth", "reply_branch_depth",
                          "prompt_extra_text_nodes", "reply_extra_text_nodes"})
CHILD_ROUTE_STRINGS = frozenset({"initial_route_class", "final_route_class",
                                "final_url_sha256", "role_match_reason",
                                "boundary_reason", "common_tag",
                                "prompt_branch_tag", "reply_branch_tag",
                                "prompt_accessible_label", "reply_accessible_label",
                                "region_candidate_reason", "prompt_extra_text_kind",
                                "reply_extra_text_kind", "prompt_heading_level",
                                "reply_heading_level", "prompt_heading_presentation",
                                "reply_heading_presentation", "prompt_heading_speaker",
                                "reply_heading_speaker"})
ROLE_MATCH_REASONS = frozenset({
    "NOT_EVALUATED", "NO_MAIN", "SCAN_LIMIT", "AMBIGUOUS_NODES",
    "QUOTED_ACK", "NO_TURN", "NO_AUTHOR", "ROLE_MISMATCH",
    "AMBIGUOUS_AUTHOR", "SAME_TURN", "WRONG_ORDER", "HIDDEN_NODE",
    "VERIFIED", "UNEXPECTED_DOM",
})
ROUTE_CLASSES = frozenset({"uninspected", "pinned", "same_project_variant",
                           "same_global_conversation", "same_other_project",
                           "different_conversation", "project_landing", "home",
                           "other_chatgpt", "parameters_present", "foreign_origin",
                           "invalid_url"})
STRUCT_TAGS = frozenset({"main", "article", "section", "div", "p", "span",
                         "li", "ul", "ol", "pre", "code", "button", "other"})
STRUCT_ROLES = frozenset({"article", "group", "listitem", "paragraph",
                          "button", "heading", "region", "textbox",
                          "presentation", "none", "other"})
STRUCT_HINTS = frozenset({"conversation-turn", "message", "markdown",
                          "assistant", "user", "chat", "thread",
                          "response", "text", "none"})
CLASS_HINTS = frozenset({"markdown", "prose", "group", "relative", "whitespace",
                         "text", "assistant", "user"})
CHAIN_FIELDS = frozenset({"tag", "role", "testid_hint", "class_hints",
                          "child_elements"})
SEMANTIC_FIELDS = frozenset({"tag", "child_elements", "button_count",
                             "control_hints", "buttons_truncated",
                             "peer_within", "layout", "author_attribute_present"})
SEMANTIC_CONTROLS = frozenset({"copy", "edit", "good", "bad", "read_aloud",
                               "retry", "more"})
SEMANTIC_LAYOUTS = frozenset({"left", "center", "right", "full", "none"})
BOUNDARY_TAGS = frozenset({"none", "main", "article", "section", "div",
                           "p", "span", "li", "ul", "ol", "other"})
BOUNDARY_REASONS = frozenset({"NOT_EVALUATED", "NO_MAIN", "SCAN_LIMIT",
                              "AMBIGUOUS_NODES", "HIDDEN_NODE", "QUOTED",
                              "NO_COMMON_ROOT", "SAME_BRANCH", "TOPOLOGY_ONLY",
                              "UNEXPECTED_DOM"})
ACCESSIBLE_LABEL_KINDS = frozenset({"none", "user", "assistant", "ambiguous"})
REGION_CANDIDATE_REASONS = frozenset({
    "NOT_EVALUATED", "UNSCOPED", "SAME_MESSAGE_SHAPE", "UNEXPECTED_PEERS",
    "NESTED_QUOTE", "NESTED_TURN", "EXTRA_VISIBLE_TEXT", "SCAN_LIMIT",
    "EXCLUSIVE_TEXT_ONLY",
})
EXTRA_TEXT_KINDS = frozenset({"none", "button", "link", "heading",
                              "tooltip", "status", "paragraph", "other",
                              "mixed"})
HEADING_LEVELS = frozenset({"none", "h1", "h2", "h3", "h4", "h5", "h6",
                            "ambiguous"})
HEADING_PRESENTATIONS = frozenset({"none", "visible", "sr_only",
                                   "aria_hidden", "ambiguous"})
HEADING_SPEAKERS = frozenset({"none", "user", "assistant", "unrecognized",
                              "suppressed", "ambiguous"})


# This attests *roles*, not just visual style. In particular, a user CSS
# class, Markdown/prose wrapper, or message order alone must never certify an
# assistant response. All text remains in Chromium; only fixed enums/booleans
# are returned. The current owner chat lacks explicit author attributes, so
# it is expected to HOLD until independent message identity is evidenced.
ROLE_MATCHER_JS = r'''() => {
 const fail=(reason,scanned=true)=>({role_match_safely_evaluated:scanned,
  prompt_role_proven:false,ack_role_proven:false,
  message_pair_verified:false,role_match_reason:reason});
 const mains=document.querySelectorAll('main');
 if(mains.length!==1)return fail('NO_MAIN',false);
 const main=mains[0];
 const token='WEB18_OK_7f4e97d3c218';
 const prompt='This is an authorized one-message connection check';
 const walker=document.createTreeWalker(main,NodeFilter.SHOW_TEXT);
 let node,scanned=0,requests=[],replies=[];
 while((node=walker.nextNode())){
  if(++scanned>4000)return fail('SCAN_LIMIT',false);
  const s=node.nodeValue||'';
  if(s.includes(prompt)&&s.includes(token))requests.push(node);
  if(s.trim()===token)replies.push(node);
 }
 if(requests.length!==1||replies.length!==1)
  return fail('AMBIGUOUS_NODES');
 const request=requests[0],reply=replies[0];
 const forbidden='blockquote,q,pre,code,[data-quoted="true"],'
  +'[data-testid*="quote"],[contenteditable="true"]';
 if(reply.parentElement?.closest(forbidden))return fail('QUOTED_ACK');
 const visible=n=>!!n.parentElement&&n.parentElement.getClientRects().length>0
  &&getComputedStyle(n.parentElement).visibility!=='hidden';
 if(!visible(request)||!visible(reply))return fail('HIDDEN_NODE');
 const idPattern=/^conversation-turn(?:-[A-Za-z0-9_-]{1,64})?$/;
 const identity=n=>{
  const element=n.parentElement;
  const turn=element?.closest('[data-testid^="conversation-turn"]');
  if(!turn||!main.contains(turn)||!idPattern.test(turn.getAttribute('data-testid')||''))
   return {issue:'NO_TURN'};
  const authors=[...turn.querySelectorAll('[data-message-author-role]')];
  if(turn.hasAttribute('data-message-author-role'))authors.unshift(turn);
  if(authors.length===0)return {issue:'NO_AUTHOR'};
  if(authors.length!==1||!authors[0].contains(element))
   return {issue:'AMBIGUOUS_AUTHOR'};
  const role=authors[0].getAttribute('data-message-author-role');
  if(role!=='user'&&role!=='assistant')return {issue:'ROLE_MISMATCH'};
  return {turn,role};
 };
 const a=identity(request),b=identity(reply);
 if(a.issue)return fail(a.issue);
 if(b.issue)return fail(b.issue);
 if(a.turn===b.turn)return fail('SAME_TURN');
 if(a.role!=='user'||b.role!=='assistant')return fail('ROLE_MISMATCH');
 if(!(request.compareDocumentPosition(reply)&Node.DOCUMENT_POSITION_FOLLOWING))
  return fail('WRONG_ORDER');
 // Reject nested turns or author regions that could be quoted messages.
 if(a.turn.contains(b.turn)||b.turn.contains(a.turn))return fail('SAME_TURN');
 return {role_match_safely_evaluated:true,prompt_role_proven:true,
  ack_role_proven:true,message_pair_verified:true,role_match_reason:'VERIFIED'};
}'''


# An intentionally *diagnostic* inventory of controls near the two exact
# known nodes. It does not infer roles, never sends, and returns no labels,
# text, class names, attributes or URL: only bounded whitelisted categories.
# A later source revision must define a defensible independent role proof.
SEMANTIC_PROBE_JS = r'''() => {
 const empty={semantic_safely_observed:false,prompt_semantic:[],reply_semantic:[]};
 const mains=document.querySelectorAll('main');
 if(mains.length!==1)return empty;
 const main=mains[0],token='WEB18_OK_7f4e97d3c218';
 const prompt='This is an authorized one-message connection check';
 let requests=[],replies=[],seen=0,node;
 const walk=document.createTreeWalker(main,NodeFilter.SHOW_TEXT);
 while((node=walk.nextNode())){
  if(++seen>4000)return empty;
  const s=node.nodeValue||'';
  if(s.includes(prompt)&&s.includes(token))requests.push(node);
  if(s.trim()===token&&!node.parentElement?.closest('[contenteditable="true"]'))
   replies.push(node);
 }
 if(requests.length!==1||replies.length!==1)return empty;
 const allowedTags=new Set(['main','article','section','div','p','span',
  'li','ul','ol','pre','code','button']);
 const categories={
  copy:['copy','copy response','copy message','копировать'],
  edit:['edit','edit message','edit prompt','редактировать'],
  good:['good response','good answer','thumbs up','хороший ответ'],
  bad:['bad response','bad answer','thumbs down','плохой ответ'],
  read_aloud:['read aloud','read out loud','прочитать вслух'],
  retry:['retry','regenerate','try again','повторить'],
  more:['more','more actions','more options','ещё','другие действия']};
 const hint=b=>{
  const values=[b.getAttribute('aria-label'),b.getAttribute('title')]
   .filter(x=>typeof x==='string').map(x=>x.trim().toLowerCase());
  return Object.keys(categories).filter(k=>
   categories[k].some(known=>values.includes(known)));
 };
 const mainRect=main.getBoundingClientRect();
 const positions=e=>{
  const r=e.getBoundingClientRect();
  if(!r.width||!mainRect.width)return 'none';
  if(r.width/mainRect.width>.85)return 'full';
  const frac=((r.left+r.right)/2-mainRect.left)/mainRect.width;
  return frac<.42?'left':frac>.58?'right':'center';
 };
 const chain=(n,peer)=>{
  let e=n.parentElement,result=[];
  // Never scan the common ancestor, the entire conversation or editor.
  while(e&&e!==main&&!e.contains(peer)&&result.length<24){
   const tag=(e.tagName||'').toLowerCase();
   const buttons=[...e.querySelectorAll('button')];
   const limited=buttons.length>48;
   const found=new Set();
   for(const b of buttons.slice(0,48))for(const kind of hint(b))found.add(kind);
   result.push({tag:allowedTags.has(tag)?tag:'other',
    child_elements:Math.min(99,e.childElementCount),
    button_count:Math.min(49,buttons.length),
    control_hints:[...found].sort(),buttons_truncated:limited,
    peer_within:e.contains(peer),layout:positions(e),
    author_attribute_present:e.hasAttribute('data-message-author-role')});
   e=e.parentElement;
  }
  return result;
 };
 return {semantic_safely_observed:true,
  prompt_semantic:chain(requests[0],replies[0]),
  reply_semantic:chain(replies[0],requests[0])};
}'''


# The strongest honest conclusion here is *topological isolation*, never
# author identity or a complete-message guarantee. Current live UI lacks
# explicit turn/author markers. No raw message, attribute or URL is exported.
BOUNDARY_PROBE_JS = r'''() => {
 const empty=reason=>({boundary_safely_observed:false,
  boundary_proven:false,branches_separate:false,semantic_label_pair:false,
  region_exclusive_candidate:false,region_candidate_reason:'NOT_EVALUATED',
  prompt_extra_text_kind:'none',reply_extra_text_kind:'none',
  prompt_extra_text_nodes:0,reply_extra_text_nodes:0,
  prompt_heading_level:'none',reply_heading_level:'none',
  prompt_heading_presentation:'none',reply_heading_presentation:'none',
  prompt_heading_speaker:'none',reply_heading_speaker:'none',
  prompt_accessible_label:'none',reply_accessible_label:'none',
  boundary_reason:reason,
  common_tag:'none',prompt_branch_tag:'none',reply_branch_tag:'none',
  common_child_count:0,prompt_branch_depth:0,reply_branch_depth:0});
 try {
  const mains=[...document.querySelectorAll('main')];
  if(mains.length!==1)return empty('NO_MAIN');
  const main=mains[0],token='WEB18_OK_7f4e97d3c218';
  const prefix='This is an authorized one-message connection check';
  let requests=[],replies=[],count=0,n;
  const walk=document.createTreeWalker(main,NodeFilter.SHOW_TEXT);
  while((n=walk.nextNode())){
   if(++count>4000)return empty('SCAN_LIMIT');
   const value=n.nodeValue||'';
   if(value.includes(prefix)&&value.includes(token))requests.push(n);
   if(value.trim()===token)replies.push(n);
  }
  if(requests.length!==1||replies.length!==1)return empty('AMBIGUOUS_NODES');
  const a=requests[0],b=replies[0];
  const visible=n=>!!n.parentElement&&n.parentElement.getClientRects().length>0
   &&getComputedStyle(n.parentElement).visibility!=='hidden';
  if(!visible(a)||!visible(b))return empty('HIDDEN_NODE');
  for(const n of [a,b]){
   if(n.parentElement?.closest('blockquote,q,pre,code,[contenteditable="true"]'))
    return empty('QUOTED');
  }
  const ancestors=n=>{
   const list=[];let e=n.parentElement;
   while(e&&list.length<48){list.push(e);if(e===main)break;e=e.parentElement;}
   return list[list.length-1]===main?list:null;
  };
  const pa=ancestors(a),pb=ancestors(b);
  if(!pa||!pb)return empty('NO_COMMON_ROOT');
  const lca=pa.find(e=>pb.includes(e));
  if(!lca)return empty('NO_COMMON_ROOT');
  const branch=n=>{
   let e=n.parentElement,depth=0;
   while(e&&e!==lca&&e.parentElement!==lca){e=e.parentElement;depth++;}
   return {element:e,depth};
  };
  const aa=branch(a),bb=branch(b);
  if(!aa.element||!bb.element||aa.element===bb.element||
     aa.element===lca||bb.element===lca)return empty('SAME_BRANCH');
  const tag=e=>{
   const s=(e.tagName||'').toLowerCase();
   return ['main','article','section','div','p','span','li','ul','ol']
    .includes(s)?s:'other';
  };
  // An exact visually-hidden accessibility heading is a useful independent
  // semantic hint; no heading text or arbitrary label ever leaves the page.
  const accessibleLabel=branch=>{
   const headings=[...branch.querySelectorAll('h4,h5,h6')];
   if(headings.length>16)return 'ambiguous';
   const found=[];
   for(const h of headings){
    if(!(h.getAttribute('class')||'').split(/\s+/).includes('sr-only')||
       h.getAttribute('aria-hidden')==='true'||
       h.closest('blockquote,q,pre,code,[contenteditable="true"]'))continue;
    const s=(h.textContent||'').trim().replace(/\s+/g,' ').replace(/:$/,'')
     .toLowerCase();
    if(['you said','вы сказали','ви сказали'].includes(s))found.push('user');
    if(['chatgpt said','chatgpt ответил','chatgpt відповів'].includes(s))
     found.push('assistant');
   }
   return found.length>1?'ambiguous':found.length===1?found[0]:'none';
  };
  const promptLabel=accessibleLabel(aa.element);
  const replyLabel=accessibleLabel(bb.element);
  const extras=[{kind:'none',count:0,heading:null},
   {kind:'none',count:0,heading:null}];
  const extraKind=(leaf,root)=>{
   const inside=sel=>{
    const region=leaf.parentElement?.closest(sel);
    return !!region&&root.contains(region);
   };
   if(inside('button,[role="button"]'))return 'button';
   if(inside('[role="tooltip"]'))return 'tooltip';
   if(inside('a'))return 'link';
   if(inside('h1,h2,h3,h4,h5,h6'))return 'heading';
   if(inside('[role="status"],[role="alert"]'))return 'status';
   if(inside('p'))return 'paragraph';
   return 'other';
  };
  // Necessary-only whole-region falsification, never identity proof.
  // In particular, two paragraphs in ONE message are not region candidates.
  const regionReason=()=>{
   if(lca===main)return 'UNSCOPED';
   if(lca.childElementCount!==2)return 'UNEXPECTED_PEERS';
   if(['p','span','li'].includes(tag(aa.element))||
      ['p','span','li'].includes(tag(bb.element)))return 'SAME_MESSAGE_SHAPE';
   for(const [index,[root,known]] of [[aa.element,a],[bb.element,b]].entries()){
    if(root.querySelectorAll('blockquote,q,pre,code,[data-quoted="true"],'
     +'[data-testid*="quote"],[contenteditable="true"]').length)
     return 'NESTED_QUOTE';
    if(root.querySelectorAll('[data-testid^="conversation-turn"],'
     +'[data-message-author-role]').length>1)return 'NESTED_TURN';
    const inner=document.createTreeWalker(root,NodeFilter.SHOW_TEXT);
    let leaf,scanned=0;
    while((leaf=inner.nextNode())){
     if(++scanned>256)return 'SCAN_LIMIT';
     const s=leaf.nodeValue||'';
     if(s.length>4096)return 'SCAN_LIMIT';
     if(leaf!==known&&s.trim()&&visible(leaf)){
      const entry=extras[index],kind=extraKind(leaf,root);
      if(++entry.count>99)return 'SCAN_LIMIT';
      if(kind==='heading'&&entry.count===1){
       const heading=leaf.parentElement?.closest('h1,h2,h3,h4,h5,h6');
       entry.heading=heading&&root.contains(heading)?heading:null;
      }
      entry.kind=entry.kind==='none'?kind:entry.kind===kind?kind:'mixed';
     }
    }
   }
   return extras.some(entry=>entry.count>0)?'EXTRA_VISIBLE_TEXT':
    'EXCLUSIVE_TEXT_ONLY';
  };
  const regionCandidateReason=regionReason();
  const extraObserved=regionCandidateReason==='EXTRA_VISIBLE_TEXT';
  const headingInfo=(entry,root)=>{
   const emptyHeading={level:'none',presentation:'none',speaker:'none'};
   if(!extraObserved||entry.kind!=='heading'||entry.count!==1)
    return emptyHeading;
   const h=entry.heading;
   if(!h)return null;
   const level=(h.tagName||'').toLowerCase();
   if(!['h1','h2','h3','h4','h5','h6'].includes(level))return null;
   const parentHeading=h.parentElement?.closest('h1,h2,h3,h4,h5,h6');
   if(h.querySelectorAll('h1,h2,h3,h4,h5,h6').length||
      (parentHeading&&root.contains(parentHeading)))
    return {level:'ambiguous',presentation:'ambiguous',speaker:'ambiguous'};
   const hidden=h.getAttribute('aria-hidden')==='true';
   const srOnly=(h.getAttribute('class')||'').split(/\s+/).includes('sr-only');
   const presentation=hidden?'aria_hidden':srOnly?'sr_only':'visible';
   if(hidden)return {level,presentation,speaker:'suppressed'};
   const headingText=h.textContent||'';
   if(headingText.length>160)return {level,presentation,speaker:'unrecognized'};
   const normalized=headingText.trim().replace(/\s+/g,' ')
    .replace(/:$/,'').toLowerCase();
   const user=['you said','вы сказали','ви сказали'].includes(normalized);
   const assistant=['chatgpt said','chatgpt ответил',
    'chatgpt відповів'].includes(normalized);
   const speaker=user?'user':assistant?'assistant':'unrecognized';
   return {level,presentation,speaker};
  };
  const promptHeading=headingInfo(extras[0],aa.element);
  const replyHeading=headingInfo(extras[1],bb.element);
  if(!promptHeading||!replyHeading)return empty('UNEXPECTED_DOM');
  // A disjoint branch is evidence of topology, NOT an independently
  // attested full message boundary or assistant/user authorship.
  return {boundary_safely_observed:true,boundary_proven:false,
   region_exclusive_candidate:regionCandidateReason==='EXCLUSIVE_TEXT_ONLY',
   region_candidate_reason:regionCandidateReason,
   prompt_extra_text_kind:extraObserved?extras[0].kind:'none',
   reply_extra_text_kind:extraObserved?extras[1].kind:'none',
   prompt_extra_text_nodes:extraObserved?extras[0].count:0,
   reply_extra_text_nodes:extraObserved?extras[1].count:0,
   prompt_heading_level:promptHeading.level,reply_heading_level:replyHeading.level,
   prompt_heading_presentation:promptHeading.presentation,
   reply_heading_presentation:replyHeading.presentation,
   prompt_heading_speaker:promptHeading.speaker,
   reply_heading_speaker:replyHeading.speaker,
   semantic_label_pair:promptLabel==='user'&&replyLabel==='assistant',
   prompt_accessible_label:promptLabel,reply_accessible_label:replyLabel,
   branches_separate:true,boundary_reason:'TOPOLOGY_ONLY',
   common_tag:tag(lca),prompt_branch_tag:tag(aa.element),
   reply_branch_tag:tag(bb.element),
   common_child_count:Math.min(99,lca.childElementCount),
   prompt_branch_depth:Math.min(47,aa.depth),
   reply_branch_depth:Math.min(47,bb.depth)};
 } catch (_) {return empty('UNEXPECTED_DOM');}
}'''


# The whitelisted marker and known prompt prefix are compared *inside* the
# browser process. Only booleans and bounded counts leave that process.
CHILD_PROBE = r'''import hashlib,json,re
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright
project="g-p-6afb16c6a7e4819188b93bda33bccf59"
pin="e4ac86920ecaa44153cb0af2f97da3632dd2288f2422e0b68d97aae0d57f7432"
title_hint="Exact Token Reply"
uuid=re.compile(r"[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}\Z")
bools=("one_context","originals_exact","drafts_before","unique_pinned_title",
 "temporary_created","temporary_navigated","url_stayed_pinned",
 "main_visible","known_prompt_visible","user_role_visible","separate_ack_visible",
 "assistant_role_visible","temporary_closed","originals_preserved",
 "drafts_after","shapes_preserved","urls_preserved",
 "content_wait_met","document_ready","main_prompt_present",
 "body_prompt_present","challenge_title_visible",
 "same_chat_final","url_stable_for_read")
bools+=("structure_safely_observed","prompt_before_ack","same_turn_container",
 "role_match_safely_evaluated","prompt_role_proven","ack_role_proven",
 "message_pair_verified","semantic_safely_observed",
 "boundary_safely_observed","boundary_proven","branches_separate",
 "semantic_label_pair","region_exclusive_candidate")
out={key:False for key in bools}
out.update(before_pages=0,after_pages=0,pinned_candidates=0,
 prompt_text_nodes=0,standalone_ack_nodes=0,main_chars=0,body_chars=0,
 main_marker_occurrences=0,body_marker_occurrences=0,user_role_count=0,
 assistant_role_count=0,initial_route_class="uninspected",
 final_route_class="uninspected",final_url_sha256="",role_match_reason="NOT_EVALUATED",
 boundary_reason="NOT_EVALUATED",region_candidate_reason="NOT_EVALUATED",
 prompt_extra_text_kind="none",reply_extra_text_kind="none",
 prompt_extra_text_nodes=0,reply_extra_text_nodes=0,
 prompt_heading_level="none",reply_heading_level="none",
 prompt_heading_presentation="none",reply_heading_presentation="none",
 prompt_heading_speaker="none",reply_heading_speaker="none",
 common_tag="none",prompt_branch_tag="none",
 reply_branch_tag="none",common_child_count=0,prompt_branch_depth=0,
 reply_branch_depth=0,prompt_accessible_label="none",reply_accessible_label="none",
 prompt_chain=[],reply_chain=[],prompt_semantic=[],reply_semantic=[])
def classify(url):
 try:
  u=urlsplit(url)
  if u.scheme!="https" or u.netloc!="chatgpt.com" or u.query or u.fragment:
   return "other"
  if u.path=="/":return "home"
  parts=u.path.split("/")
  if (len(parts)>=3 and parts[1]=="g" and
      (parts[2]==project or parts[2].startswith(project+"-")) and
      "/c/" not in u.path):return "project"
 except ValueError:pass
 return "other"
def scoped_url(href):
 if type(href) is not str or not 1<=len(href)<=2048:return None
 url="https://chatgpt.com"+href if href.startswith("/") and not href.startswith("//") else href
 try:
  u=urlsplit(url)
  parts=u.path.split("/")
  if (u.scheme=="https" and u.netloc=="chatgpt.com" and
      not u.query and not u.fragment and len(parts)==5 and
      parts[1]=="g" and parts[3]=="c" and uuid.fullmatch(parts[4]) and
      (parts[2]==project or parts[2].startswith(project+"-"))):
   return "https://chatgpt.com"+u.path
 except ValueError:pass
 return None
def route_state(url,target):
 # Bounded, query-free route shape only. Never export a raw URL or chat UUID.
 if type(url) is not str or len(url)>2048:return "invalid_url",""
 try:
  u=urlsplit(url)
  if u.scheme!="https" or u.netloc!="chatgpt.com":
   return "foreign_origin",""
  if u.query or u.fragment:return "parameters_present",""
  if url==target:return "pinned",pin
  normalized=u.path[:-1] if u.path.endswith("/") and u.path!="/" else u.path
  parts=normalized.split("/");chat_id=target.rsplit("/",1)[-1]
  kind=""
  if len(parts)==5 and parts[1]=="g" and parts[3]=="c" and uuid.fullmatch(parts[4]):
   if parts[4]!=chat_id:return "different_conversation",""
   if parts[2]==project or parts[2].startswith(project+"-"):
    kind="same_project_variant"
   else:return "same_other_project",""
  elif len(parts)==3 and parts[1]=="c" and uuid.fullmatch(parts[2]):
   if parts[2]!=chat_id:return "different_conversation",""
   kind="same_global_conversation"
  elif u.path=="/":return "home",""
  elif classify(url)=="project":return "project_landing",""
  else:return "other_chatgpt",""
  return kind,hashlib.sha256(url.encode("ascii")).hexdigest()
 except (UnicodeEncodeError,ValueError):return "invalid_url",""
def draft(e):return e.evaluate("n => !!(n.textContent||'').trim()") is True
def shape(e):return e.evaluate("n => [(n.textContent||'').length,n.childElementCount]")
def ack_observation(page):
 return page.evaluate("""() => {
  const main=document.querySelector('main');
  const body=document.body;
  const token='WEB18_OK_7f4e97d3c218';
  const prompt='This is an authorized one-message connection check';
  const mainText=main?.innerText||'';
  const bodyText=body?.innerText||'';
  const countToken=s=>Math.min(99,s.split(token).length-1);
  let promptCount=0,replyCount=0,assistantRole=false,userRole=false;
  if(main){
   const walker=document.createTreeWalker(main,NodeFilter.SHOW_TEXT);
   let node,count=0;
   while((node=walker.nextNode()) && count++<4000){
    const value=node.nodeValue||'';
    if(value.includes(token) && value.includes(prompt)){
     promptCount++;
     if(node.parentElement?.closest('[data-message-author-role="user"]'))
      userRole=true;
    }
    if(value.trim()===token && !node.parentElement?.closest('[contenteditable="true"]')){
     replyCount++;
     if(node.parentElement?.closest('[data-message-author-role="assistant"]'))
      assistantRole=true;
    }
   }
  }
  const shown=e=>!!e && e.getClientRects().length>0 &&
   getComputedStyle(e).visibility!=='hidden';
  return {main_visible:shown(main),known_prompt_visible:promptCount>0,
   user_role_visible:userRole,
   separate_ack_visible:replyCount>0,assistant_role_visible:assistantRole,
   prompt_text_nodes:Math.min(99,promptCount),
   standalone_ack_nodes:Math.min(99,replyCount),
   document_ready:document.readyState==='complete',
   main_prompt_present:mainText.includes(prompt),
   body_prompt_present:bodyText.includes(prompt),
   challenge_title_visible:/just a moment|attention required|checking your browser/i.test(document.title),
   main_chars:Math.min(9999,mainText.length),body_chars:Math.min(9999,bodyText.length),
   main_marker_occurrences:countToken(mainText),
   body_marker_occurrences:countToken(bodyText),
   user_role_count:Math.min(99,document.querySelectorAll('[data-message-author-role="user"]').length),
   assistant_role_count:Math.min(99,document.querySelectorAll('[data-message-author-role="assistant"]').length)};
 }""")
def structure_observation(page):
 return page.evaluate("""() => {
  const main=document.querySelector('main');
  const token='WEB18_OK_7f4e97d3c218';
  const prompt='This is an authorized one-message connection check';
  const empty={structure_safely_observed:false,prompt_before_ack:false,
   same_turn_container:false,prompt_chain:[],reply_chain:[]};
  if(!main)return empty;
  const walker=document.createTreeWalker(main,NodeFilter.SHOW_TEXT);
  let node,count=0,requests=[],replies=[];
  while((node=walker.nextNode()) && count++<4000){
   const s=node.nodeValue||'';
   if(s.includes(prompt) && s.includes(token))requests.push(node);
   if(s.trim()===token && !node.parentElement?.closest('[contenteditable="true"]'))
    replies.push(node);
  }
  if(requests.length!==1 || replies.length!==1)return empty;
  const tags=new Set(['main','article','section','div','p','span','li',
   'ul','ol','pre','code','button']);
  const roles=new Set(['article','group','listitem','paragraph','button',
   'heading','region','textbox','presentation']);
  const hints=['conversation-turn','message','markdown','assistant','user',
   'chat','thread','response','text'];
  const classes=['markdown','prose','group','relative','whitespace',
   'text','assistant','user'];
  const chain=n=>{
   const result=[];let e=n.parentElement;
   while(e && result.length<12){
    const tag=(e.tagName||'').toLowerCase();
    const role=(e.getAttribute('role')||'').toLowerCase();
    const testid=(e.getAttribute('data-testid')||'').toLowerCase();
    const css=[...e.classList].map(x=>x.toLowerCase());
    result.push({tag:tags.has(tag)?tag:'other',
     role:!role?'none':roles.has(role)?role:'other',
     testid_hint:hints.find(h=>testid.includes(h))||'none',
     class_hints:classes.filter(h=>css.some(c=>c.includes(h))).slice(0,4),
     child_elements:Math.min(99,e.childElementCount)});
    if(e===main)break;
    e=e.parentElement;
   }
   return result;
  };
  const turn=n=>n.parentElement?.closest('[data-testid*="conversation-turn"]');
  const a=turn(requests[0]),b=turn(replies[0]);
  return {structure_safely_observed:true,
   prompt_before_ack:!!(requests[0].compareDocumentPosition(replies[0]) &
    Node.DOCUMENT_POSITION_FOLLOWING),
   same_turn_container:!!a && a===b,
   prompt_chain:chain(requests[0]),reply_chain:chain(replies[0])};
 }""")
def role_match_observation(page):
 return page.evaluate(__WEB18_ROLE_MATCHER_JS__)
def semantic_observation(page):
 return page.evaluate(__WEB18_SEMANTIC_PROBE_JS__)
def boundary_observation(page):
 return page.evaluate(__WEB18_BOUNDARY_PROBE_JS__)
with sync_playwright() as p:
 browser=p.chromium.connect_over_cdp("http://127.0.0.1:9222",timeout=15000)
 out["one_context"]=len(browser.contexts)==1
 if out["one_context"]:
  context=browser.contexts[0];originals=list(context.pages)
  urls=[page.url for page in originals]
  out["before_pages"]=min(99,len(originals))
  homes=[page for page in originals if classify(page.url)=="home"]
  projects=[page for page in originals if classify(page.url)=="project"]
  out["originals_exact"]=(len(originals)==2 and len(homes)==1 and
   len(projects)==1 and homes[0] is not projects[0])
  if out["originals_exact"]:
   editors=[page.locator('[contenteditable="true"][role="textbox"]') for page in (homes[0],projects[0])]
   valid=all(e.count()==1 and e.is_visible() for e in editors)
   before=[shape(e) for e in editors] if valid else None
   out["drafts_before"]=valid and all(draft(e) for e in editors)
   if out["drafts_before"]:
    anchors=projects[0].locator('a[href]')
    if anchors.count()<=256:
     entries=anchors.evaluate_all("""els=>els.map(e=>({
      href:e.getAttribute('href')||'',
      hint:[e.getAttribute('title')||'',e.getAttribute('aria-label')||'',
       e.innerText||''].some(s=>s.trim()==='Exact Token Reply')
     }))""")
     candidates=set();hinted_scoped=set()
     if type(entries) is list and len(entries)==anchors.count():
      for entry in entries:
       if (type(entry) is not dict or set(entry)!={"href","hint"} or
           type(entry["hint"]) is not bool):break
       url=scoped_url(entry["href"])
       if url and entry["hint"]:
        hinted_scoped.add(url)
        if hashlib.sha256(url.encode("ascii")).hexdigest()==pin:
         candidates.add(url)
      else:
       out["pinned_candidates"]=min(99,len(candidates))
       out["unique_pinned_title"]=(len(hinted_scoped)==1 and
        len(candidates)==1)
       if out["unique_pinned_title"]:
        target=next(iter(candidates));temp=None
        try:
         # New page only; never navigate either original or read other chats.
         temp=context.new_page();out["temporary_created"]=True
         temp.goto(target,wait_until="domcontentloaded",timeout=25000)
         out["temporary_navigated"]=True
         temp.locator('main').wait_for(state="visible",timeout=12000)
         out["initial_route_class"],_=route_state(temp.url,target)
         allowed=("pinned","same_project_variant","same_global_conversation")
         if out["initial_route_class"] in allowed:
          # Wait for actual known content, not just a visible page shell.
          # The predicate returns only a boolean; raw page text stays in Chromium.
          try:
           temp.wait_for_function("""() => {
            const s=document.body?.innerText||'';
            return s.includes('This is an authorized one-message connection check') &&
             s.split('WEB18_OK_7f4e97d3c218').length>=3;
           }""",timeout=20000)
           out["content_wait_met"]=True
          except Exception:
           pass
          inspected_url=temp.url
          route_class,route_sha=route_state(inspected_url,target)
          out["final_route_class"]=route_class
          out["final_url_sha256"]=route_sha
          out["same_chat_final"]=route_class in allowed
          out["url_stayed_pinned"]=inspected_url==target
          if out["same_chat_final"]:
           response=ack_observation(temp)
           if (type(response) is dict and set(response)=={
              "main_visible","known_prompt_visible","user_role_visible","separate_ack_visible",
              "assistant_role_visible","prompt_text_nodes","standalone_ack_nodes",
              "document_ready","main_prompt_present","body_prompt_present",
              "challenge_title_visible","main_chars","body_chars",
              "main_marker_occurrences","body_marker_occurrences",
              "user_role_count","assistant_role_count"} and
              all(type(response[k]) is bool for k in (
               "main_visible","known_prompt_visible","user_role_visible","separate_ack_visible",
               "assistant_role_visible","document_ready","main_prompt_present",
               "body_prompt_present","challenge_title_visible")) and
              all(type(response[k]) is int and 0<=response[k]<=
                  (9999 if k in ("main_chars","body_chars") else 99) for k in (
               "prompt_text_nodes","standalone_ack_nodes","main_chars","body_chars",
               "main_marker_occurrences","body_marker_occurrences",
               "user_role_count","assistant_role_count"))):
            if temp.url==inspected_url:
             out["url_stable_for_read"]=True
             out.update(response)
             if (response["known_prompt_visible"] and response["separate_ack_visible"]
                 and response["prompt_text_nodes"]==1
                 and response["standalone_ack_nodes"]==1):
              structure=structure_observation(temp)
              safe_types=(type(structure) is dict and set(structure)=={
               "structure_safely_observed","prompt_before_ack",
               "same_turn_container","prompt_chain","reply_chain"} and
               all(type(structure[k]) is bool for k in (
                "structure_safely_observed","prompt_before_ack","same_turn_container"))
               and all(type(structure[k]) is list and len(structure[k])<=12 for k in (
                "prompt_chain","reply_chain")) and
               all(type(item) is dict and set(item)=={
                 "tag","role","testid_hint","class_hints","child_elements"}
                 and type(item["tag"]) is str and item["tag"] in (
                  "main","article","section","div","p","span","li",
                  "ul","ol","pre","code","button","other")
                 and type(item["role"]) is str and item["role"] in (
                  "article","group","listitem","paragraph","button",
                  "heading","region","textbox","presentation","none","other")
                 and type(item["testid_hint"]) is str and item["testid_hint"] in (
                  "conversation-turn","message","markdown","assistant","user",
                  "chat","thread","response","text","none")
                 and type(item["class_hints"]) is list
                 and len(item["class_hints"])<=4
                 and all(type(v) is str and v in (
                  "markdown","prose","group","relative","whitespace",
                  "text","assistant","user") for v in item["class_hints"])
                 and type(item["child_elements"]) is int
                 and 0<=item["child_elements"]<=99
                 for k in ("prompt_chain","reply_chain") for item in structure[k]))
              if safe_types and temp.url==inspected_url:
               out.update(structure)
               if structure["structure_safely_observed"]:
                match=role_match_observation(temp)
                if (type(match) is dict and set(match)=={
                     "role_match_safely_evaluated","prompt_role_proven",
                     "ack_role_proven","message_pair_verified","role_match_reason"}
                    and all(type(match[k]) is bool for k in (
                     "role_match_safely_evaluated","prompt_role_proven",
                     "ack_role_proven","message_pair_verified"))
                    and type(match["role_match_reason"]) is str
                    and match["role_match_reason"] in __WEB18_ROLE_REASONS__
                    and (match["message_pair_verified"] == (
                     match["role_match_reason"]=="VERIFIED"))
                    and (match["message_pair_verified"] == (
                     match["prompt_role_proven"] and match["ack_role_proven"]))
                    and (not match["message_pair_verified"] or
                     match["role_match_safely_evaluated"])
                    and temp.url==inspected_url):
                 out.update(match)
                if temp.url==inspected_url:
                 semantic=semantic_observation(temp)
                 sane=(type(semantic) is dict and set(semantic)=={
                  "semantic_safely_observed","prompt_semantic","reply_semantic"}
                  and type(semantic["semantic_safely_observed"]) is bool
                  and all(type(semantic[k]) is list and len(semantic[k])<=24
                   for k in ("prompt_semantic","reply_semantic"))
                  and all(type(item) is dict and set(item)=={
                   "tag","child_elements","button_count","control_hints",
                   "buttons_truncated","peer_within","layout",
                   "author_attribute_present"}
                   and type(item["tag"]) is str and item["tag"] in __WEB18_STRUCT_TAGS__
                   and type(item["child_elements"]) is int
                   and 0<=item["child_elements"]<=99
                   and type(item["button_count"]) is int
                   and 0<=item["button_count"]<=49
                   and type(item["control_hints"]) is list
                   and len(item["control_hints"])<=7
                   and len(set(item["control_hints"]))==len(item["control_hints"])
                   and all(type(h) is str and h in __WEB18_SEMANTIC_CONTROLS__
                    for h in item["control_hints"])
                   and type(item["buttons_truncated"]) is bool
                   and type(item["peer_within"]) is bool
                   and type(item["author_attribute_present"]) is bool
                   and type(item["layout"]) is str
                   and item["layout"] in __WEB18_SEMANTIC_LAYOUTS__
                   for k in ("prompt_semantic","reply_semantic")
                   for item in semantic[k]))
                 if sane and temp.url==inspected_url:
                  out.update(semantic)
                if temp.url==inspected_url:
                 boundary=boundary_observation(temp)
                 expected={"boundary_safely_observed","boundary_proven",
                  "branches_separate","semantic_label_pair","boundary_reason",
                  "region_exclusive_candidate","region_candidate_reason",
                  "prompt_extra_text_kind","reply_extra_text_kind",
                  "prompt_extra_text_nodes","reply_extra_text_nodes",
                  "prompt_heading_level","reply_heading_level",
                  "prompt_heading_presentation","reply_heading_presentation",
                  "prompt_heading_speaker","reply_heading_speaker",
                  "prompt_accessible_label","reply_accessible_label","common_tag",
                  "prompt_branch_tag","reply_branch_tag","common_child_count",
                  "prompt_branch_depth","reply_branch_depth"}
                 sane=(type(boundary) is dict and set(boundary)==expected
                  and all(type(boundary[k]) is bool for k in (
                   "boundary_safely_observed","boundary_proven",
                   "branches_separate","semantic_label_pair",
                   "region_exclusive_candidate"))
                  and boundary["boundary_proven"] is False
                  and type(boundary["boundary_reason"]) is str
                  and boundary["boundary_reason"] in __WEB18_BOUNDARY_REASONS__
                  and type(boundary["region_candidate_reason"]) is str
                  and boundary["region_candidate_reason"] in __WEB18_REGION_CANDIDATE_REASONS__
                  and all(type(boundary[k]) is str and
                   boundary[k] in __WEB18_EXTRA_TEXT_KINDS__ for k in (
                   "prompt_extra_text_kind","reply_extra_text_kind"))
                  and all(type(boundary[k]) is int and
                   0<=boundary[k]<=99 for k in (
                   "prompt_extra_text_nodes","reply_extra_text_nodes"))
                  and all((boundary[kind]=="none") == (boundary[count]==0)
                   for kind,count in (("prompt_extra_text_kind","prompt_extra_text_nodes"),
                    ("reply_extra_text_kind","reply_extra_text_nodes")))
                  and ((boundary["region_candidate_reason"]=="EXTRA_VISIBLE_TEXT") ==
                   (boundary["prompt_extra_text_nodes"]+
                    boundary["reply_extra_text_nodes"]>0))
                  and all(type(boundary[k]) is str and
                   boundary[k] in allowed for allowed,fields in (
                    (__WEB18_HEADING_LEVELS__,("prompt_heading_level","reply_heading_level")),
                    (__WEB18_HEADING_PRESENTATIONS__,("prompt_heading_presentation","reply_heading_presentation")),
                    (__WEB18_HEADING_SPEAKERS__,("prompt_heading_speaker","reply_heading_speaker")))
                   for k in fields)
                  and all((boundary[p+"_heading_level"]!="none") == (
                   boundary["region_candidate_reason"]=="EXTRA_VISIBLE_TEXT" and
                   boundary[p+"_extra_text_kind"]=="heading" and
                   boundary[p+"_extra_text_nodes"]==1)
                   for p in ("prompt","reply"))
                  and all((boundary[p+"_heading_level"]=="none") ==
                   (boundary[p+"_heading_presentation"]=="none") ==
                   (boundary[p+"_heading_speaker"]=="none")
                   for p in ("prompt","reply"))
                  and all((boundary[p+"_heading_level"]=="ambiguous") ==
                   (boundary[p+"_heading_presentation"]=="ambiguous") ==
                   (boundary[p+"_heading_speaker"]=="ambiguous")
                   for p in ("prompt","reply"))
                  and all((boundary[p+"_heading_presentation"]=="aria_hidden") == (
                   boundary[p+"_heading_speaker"]=="suppressed")
                   for p in ("prompt","reply"))
                  and boundary["region_exclusive_candidate"] == (
                   boundary["region_candidate_reason"]=="EXCLUSIVE_TEXT_ONLY")
                  and (boundary["boundary_safely_observed"] or
                   boundary["region_candidate_reason"]=="NOT_EVALUATED")
                  and (not boundary["boundary_safely_observed"] or
                   boundary["region_candidate_reason"]!="NOT_EVALUATED")
                  and all(type(boundary[k]) is str
                   and boundary[k] in __WEB18_ACCESSIBLE_LABEL_KINDS__
                   for k in ("prompt_accessible_label","reply_accessible_label"))
                  and boundary["semantic_label_pair"] == (
                   boundary["prompt_accessible_label"]=="user" and
                   boundary["reply_accessible_label"]=="assistant")
                  and all(type(boundary[k]) is str
                   and boundary[k] in __WEB18_BOUNDARY_TAGS__
                   for k in ("common_tag","prompt_branch_tag",
                             "reply_branch_tag"))
                  and all(type(boundary[k]) is int
                   and 0<=boundary[k]<=99 for k in (
                    "common_child_count","prompt_branch_depth",
                    "reply_branch_depth"))
                  and boundary["branches_separate"] ==
                   (boundary["boundary_reason"]=="TOPOLOGY_ONLY")
                  and boundary["boundary_safely_observed"] ==
                   boundary["branches_separate"]
                  and (boundary["boundary_safely_observed"] or (
                   boundary["semantic_label_pair"] is False and
                   boundary["prompt_accessible_label"]=="none" and
                   boundary["reply_accessible_label"]=="none" and
                   boundary["common_tag"]=="none" and
                   boundary["prompt_branch_tag"]=="none" and
                   boundary["reply_branch_tag"]=="none" and
                   boundary["common_child_count"]==0 and
                   boundary["prompt_branch_depth"]==0 and
                   boundary["reply_branch_depth"]==0)))
                 if sane and temp.url==inspected_url:
                  out.update(boundary)
              elif temp.url!=inspected_url:
               out["url_stable_for_read"]=False
               out["final_route_class"],out["final_url_sha256"]=route_state(temp.url,target)
               out["same_chat_final"]=out["final_route_class"] in allowed
               out["url_stayed_pinned"]=temp.url==target
            else:
             out["final_route_class"],out["final_url_sha256"]=route_state(temp.url,target)
             out["same_chat_final"]=out["final_route_class"] in allowed
             out["url_stayed_pinned"]=temp.url==target
           # A redirect during the last DOM evaluation must revoke ALL
           # earlier evidence, even if it remains within the same chat ID.
           if temp.url!=inspected_url:
            out["url_stable_for_read"]=False
            out["final_route_class"],out["final_url_sha256"]=route_state(temp.url,target)
            out["same_chat_final"]=out["final_route_class"] in allowed
            out["url_stayed_pinned"]=temp.url==target
            out.update(message_pair_verified=False,prompt_role_proven=False,
             ack_role_proven=False,role_match_safely_evaluated=False,
             role_match_reason="UNEXPECTED_DOM",structure_safely_observed=False,
             prompt_chain=[],reply_chain=[],semantic_safely_observed=False,
             prompt_semantic=[],reply_semantic=[],boundary_safely_observed=False,
             boundary_proven=False,branches_separate=False,semantic_label_pair=False,
             region_exclusive_candidate=False,region_candidate_reason="NOT_EVALUATED",
             prompt_extra_text_kind="none",reply_extra_text_kind="none",
             prompt_extra_text_nodes=0,reply_extra_text_nodes=0,
             prompt_heading_level="none",reply_heading_level="none",
             prompt_heading_presentation="none",reply_heading_presentation="none",
             prompt_heading_speaker="none",reply_heading_speaker="none",
             boundary_reason="UNEXPECTED_DOM",common_tag="none",
             prompt_branch_tag="none",reply_branch_tag="none",
             common_child_count=0,prompt_branch_depth=0,reply_branch_depth=0,
             prompt_accessible_label="none",reply_accessible_label="none")
         else:
          out["final_route_class"],out["final_url_sha256"]=route_state(temp.url,target)
        except Exception:
         # No retry, no unknown-effect resend; cleanup still runs.
         pass
        finally:
         if temp is not None:
          try:
           temp.close(run_before_unload=False)
           out["temporary_closed"]=temp not in context.pages
          except Exception:pass
   out["drafts_after"]=valid and all(draft(e) for e in editors)
   out["shapes_preserved"]=before is not None and before==[shape(e) for e in editors]
  current=list(context.pages)
  out["after_pages"]=min(99,len(current))
  out["originals_preserved"]=(len(current)==2 and
   all(any(p is old for p in current) for old in originals))
  out["urls_preserved"]=(out["originals_preserved"] and
   all(p.url==old for p,old in zip(originals,urls)))
print("WEB18_PINNED_ACK_CHILD "+json.dumps(out,sort_keys=True,separators=(",",":")))
'''
CHILD_PROBE = CHILD_PROBE.replace("__WEB18_ROLE_MATCHER_JS__", repr(ROLE_MATCHER_JS))
CHILD_PROBE = CHILD_PROBE.replace("__WEB18_ROLE_REASONS__", repr(ROLE_MATCH_REASONS))
CHILD_PROBE = CHILD_PROBE.replace("__WEB18_SEMANTIC_PROBE_JS__", repr(SEMANTIC_PROBE_JS))
CHILD_PROBE = CHILD_PROBE.replace("__WEB18_BOUNDARY_PROBE_JS__", repr(BOUNDARY_PROBE_JS))
CHILD_PROBE = CHILD_PROBE.replace("__WEB18_STRUCT_TAGS__", repr(STRUCT_TAGS))
CHILD_PROBE = CHILD_PROBE.replace("__WEB18_SEMANTIC_CONTROLS__", repr(SEMANTIC_CONTROLS))
CHILD_PROBE = CHILD_PROBE.replace("__WEB18_SEMANTIC_LAYOUTS__", repr(SEMANTIC_LAYOUTS))
CHILD_PROBE = CHILD_PROBE.replace("__WEB18_BOUNDARY_TAGS__", repr(BOUNDARY_TAGS))
CHILD_PROBE = CHILD_PROBE.replace("__WEB18_BOUNDARY_REASONS__", repr(BOUNDARY_REASONS))
CHILD_PROBE = CHILD_PROBE.replace("__WEB18_ACCESSIBLE_LABEL_KINDS__", repr(ACCESSIBLE_LABEL_KINDS))
CHILD_PROBE = CHILD_PROBE.replace("__WEB18_REGION_CANDIDATE_REASONS__", repr(REGION_CANDIDATE_REASONS))
CHILD_PROBE = CHILD_PROBE.replace("__WEB18_EXTRA_TEXT_KINDS__", repr(EXTRA_TEXT_KINDS))
CHILD_PROBE = CHILD_PROBE.replace("__WEB18_HEADING_LEVELS__", repr(HEADING_LEVELS))
CHILD_PROBE = CHILD_PROBE.replace("__WEB18_HEADING_PRESENTATIONS__", repr(HEADING_PRESENTATIONS))
CHILD_PROBE = CHILD_PROBE.replace("__WEB18_HEADING_SPEAKERS__", repr(HEADING_SPEAKERS))


def module(name: str):
    spec = importlib.util.spec_from_file_location(name, HERE / (name + ".py"))
    if spec is None or spec.loader is None:
        raise RuntimeError("missing approved browser component")
    value = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(value)
    return value


def parse_child(value: str) -> dict:
    marker = "WEB18_PINNED_ACK_CHILD "
    if (type(value) is not str or not value.startswith(marker)
            or len(value) > 20000 or value.count("\n") > 1):
        raise RuntimeError("untrusted pinned ACK metadata; HOLD")
    try:
        doc = json.loads(value.removeprefix(marker))
    except (TypeError, ValueError):
        raise RuntimeError("invalid pinned ACK metadata; HOLD") from None
    if (type(doc) is not dict or set(doc) != CHILD_BOOLS | CHILD_COUNTS | CHILD_ROUTE_STRINGS | {"prompt_chain", "reply_chain", "prompt_semantic", "reply_semantic"}
            or any(type(doc[key]) is not bool for key in CHILD_BOOLS)
            or any(type(doc[key]) is not int or not 0 <= doc[key] <=
                   (9999 if key in {"main_chars", "body_chars"} else 99)
                   for key in CHILD_COUNTS)
            or any(type(doc[key]) is not str or doc[key] not in ROUTE_CLASSES
                   for key in ("initial_route_class", "final_route_class"))
            or type(doc["final_url_sha256"]) is not str
            or type(doc["role_match_reason"]) is not str
            or doc["role_match_reason"] not in ROLE_MATCH_REASONS
            or type(doc["boundary_reason"]) is not str
            or doc["boundary_reason"] not in BOUNDARY_REASONS
            or type(doc["region_candidate_reason"]) is not str
            or doc["region_candidate_reason"] not in REGION_CANDIDATE_REASONS
            or any(type(doc[k]) is not str or doc[k] not in EXTRA_TEXT_KINDS
                   for k in ("prompt_extra_text_kind", "reply_extra_text_kind"))
            or any((doc[kind] == "none") != (doc[count] == 0)
                   for kind, count in (("prompt_extra_text_kind", "prompt_extra_text_nodes"),
                                       ("reply_extra_text_kind", "reply_extra_text_nodes")))
            or ((doc["region_candidate_reason"] == "EXTRA_VISIBLE_TEXT") !=
                (doc["prompt_extra_text_nodes"] + doc["reply_extra_text_nodes"] > 0))
            or any(type(doc[k]) is not str or doc[k] not in allowed
                   for allowed, fields in ((HEADING_LEVELS, ("prompt_heading_level", "reply_heading_level")),
                                           (HEADING_PRESENTATIONS, ("prompt_heading_presentation", "reply_heading_presentation")),
                                           (HEADING_SPEAKERS, ("prompt_heading_speaker", "reply_heading_speaker")))
                   for k in fields)
            or any((doc[p + "_heading_level"] != "none") != (
                   doc["region_candidate_reason"] == "EXTRA_VISIBLE_TEXT"
                   and doc[p + "_extra_text_kind"] == "heading"
                   and doc[p + "_extra_text_nodes"] == 1)
                   for p in ("prompt", "reply"))
            or any(not ((doc[p + "_heading_level"] == "none") ==
                        (doc[p + "_heading_presentation"] == "none") ==
                        (doc[p + "_heading_speaker"] == "none"))
                   for p in ("prompt", "reply"))
            or any(not ((doc[p + "_heading_level"] == "ambiguous") ==
                        (doc[p + "_heading_presentation"] == "ambiguous") ==
                        (doc[p + "_heading_speaker"] == "ambiguous"))
                   for p in ("prompt", "reply"))
            or any((doc[p + "_heading_presentation"] == "aria_hidden") != (
                   doc[p + "_heading_speaker"] == "suppressed")
                   for p in ("prompt", "reply"))
            or doc["region_exclusive_candidate"] != (
                doc["region_candidate_reason"] == "EXCLUSIVE_TEXT_ONLY")
            or (doc["boundary_safely_observed"] ==
                (doc["region_candidate_reason"] == "NOT_EVALUATED"))
            or any(type(doc[k]) is not str or doc[k] not in ACCESSIBLE_LABEL_KINDS
                   for k in ("prompt_accessible_label", "reply_accessible_label"))
            or doc["semantic_label_pair"] != (
                doc["prompt_accessible_label"] == "user"
                and doc["reply_accessible_label"] == "assistant")
            or any(type(doc[k]) is not str or doc[k] not in BOUNDARY_TAGS
                   for k in ("common_tag", "prompt_branch_tag", "reply_branch_tag"))
            or doc["boundary_proven"] is not False
            or doc["branches_separate"] != (doc["boundary_reason"] == "TOPOLOGY_ONLY")
            or doc["boundary_safely_observed"] != doc["branches_separate"]
            or (doc["boundary_safely_observed"] and (
                doc["common_child_count"] < 2
                or doc["prompt_branch_tag"] == "none"
                or doc["reply_branch_tag"] == "none"
                or doc["prompt_branch_depth"] > 47
                or doc["reply_branch_depth"] > 47))
            or (not doc["boundary_safely_observed"] and (
                doc["semantic_label_pair"] is not False
                or doc["prompt_accessible_label"] != "none"
                or doc["reply_accessible_label"] != "none"
                or
                any(doc[k] != "none" for k in (
                    "common_tag", "prompt_branch_tag", "reply_branch_tag"))
                or any(doc[k] != 0 for k in (
                    "common_child_count", "prompt_branch_depth", "reply_branch_depth"))))
            or doc["message_pair_verified"] != (doc["role_match_reason"] == "VERIFIED")
            or doc["message_pair_verified"] != (
                doc["prompt_role_proven"] and doc["ack_role_proven"])
            or (doc["message_pair_verified"] and not doc["role_match_safely_evaluated"])
            or (re.fullmatch(r"[0-9a-f]{64}", doc["final_url_sha256"]) is None
                if doc["final_route_class"] in {"pinned", "same_project_variant",
                                                 "same_global_conversation"}
                else doc["final_url_sha256"] != "")
            or any(type(doc[key]) is not list or len(doc[key]) > 12
                   for key in ("prompt_chain", "reply_chain"))
            or any(type(item) is not dict or set(item) != CHAIN_FIELDS
                   or type(item["tag"]) is not str or item["tag"] not in STRUCT_TAGS
                   or type(item["role"]) is not str or item["role"] not in STRUCT_ROLES
                   or type(item["testid_hint"]) is not str
                   or item["testid_hint"] not in STRUCT_HINTS
                   or type(item["class_hints"]) is not list
                   or len(item["class_hints"]) > 4
                   or any(type(v) is not str or v not in CLASS_HINTS
                          for v in item["class_hints"])
                   or type(item["child_elements"]) is not int
                   or not 0 <= item["child_elements"] <= 99
                   for key in ("prompt_chain", "reply_chain") for item in doc[key])
            or any(type(doc[key]) is not list or len(doc[key])>24
                   for key in ("prompt_semantic", "reply_semantic"))
            or any(type(item) is not dict or set(item)!=SEMANTIC_FIELDS
                   or type(item["tag"]) is not str or item["tag"] not in STRUCT_TAGS
                   or type(item["child_elements"]) is not int
                   or not 0<=item["child_elements"]<=99
                   or type(item["button_count"]) is not int
                   or not 0<=item["button_count"]<=49
                   or type(item["control_hints"]) is not list
                   or len(item["control_hints"])>7
                   or len(set(item["control_hints"]))!=len(item["control_hints"])
                   or any(type(h) is not str or h not in SEMANTIC_CONTROLS
                          for h in item["control_hints"])
                   or type(item["buttons_truncated"]) is not bool
                   or type(item["peer_within"]) is not bool
                   or type(item["author_attribute_present"]) is not bool
                   or type(item["layout"]) is not str
                   or item["layout"] not in SEMANTIC_LAYOUTS
                   for key in ("prompt_semantic", "reply_semantic")
                   for item in doc[key])):
        raise RuntimeError("unsafe pinned ACK metadata shape; HOLD")
    return doc


def main() -> None:
    browser = module("web18_persistent_chromium")
    installer = module("web18_install_reboot_autostart")
    browser.baseline()
    if (os.geteuid() != 0 or os.environ.get("AE_EXPECTED_CURRENT") != EXPECTED
            or not re.fullmatch(r"[0-9a-f]{32}", os.environ.get("AE_REQUEST_ID", ""))):
        raise RuntimeError("authenticated owner pinned ACK read-only gate required")
    if not installer.current_browser_healthy():
        raise RuntimeError("existing browser unhealthy; HOLD")
    runtime = ROOT / "web18-web-runtimes" / RUNTIME_SOURCE
    manifest = runtime / "web18-runtime-manifest.json"
    if (runtime.is_symlink() or not runtime.is_dir() or manifest.is_symlink()
            or not manifest.is_file()):
        raise RuntimeError("isolated Playwright runtime missing; HOLD")
    entry = json.loads(manifest.read_text(encoding="utf-8"))
    if (entry.get("source_commit") != RUNTIME_SOURCE
            or entry.get("playwright") != "1.65.2"):
        raise RuntimeError("isolated runtime identity changed; HOLD")
    python = runtime / "venv/bin/python"
    if not python.is_file():
        raise RuntimeError("isolated Python not present; HOLD")
    child = subprocess.run(["/usr/sbin/runuser", "-u", "ae-runtime", "--",
                            str(python), "-I", "-c", CHILD_PROBE],
                           stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                           stderr=subprocess.DEVNULL, text=True, check=False,
                           timeout=100)
    if child.returncode:
        raise RuntimeError("unprivileged pinned ACK probe failed; HOLD")
    record = parse_child(child.stdout)
    browser.baseline()
    if not installer.current_browser_healthy():
        raise RuntimeError("browser changed during pinned ACK probe; HOLD")
    intact = (record["one_context"] and record["originals_exact"]
              and record["drafts_before"] and record["drafts_after"]
              and record["shapes_preserved"] and record["originals_preserved"]
              and record["urls_preserved"] and record["after_pages"] == 2)
    observed = (intact and record["unique_pinned_title"]
                and record["temporary_created"] and record["temporary_navigated"]
                and record["temporary_closed"] and record["url_stayed_pinned"]
                and record["url_stable_for_read"] and record["same_chat_final"]
                and record["main_visible"] and record["known_prompt_visible"]
                and record["user_role_visible"]
                and record["separate_ack_visible"] and record["assistant_role_visible"]
                and record["prompt_text_nodes"] >= 1
                and record["standalone_ack_nodes"] >= 1)
    # A canonical project URL and a structural role proof are both necessary
    # for any future role-based acceptance. The existing pin contract remains
    # conservative: this diagnostic never promotes a canonical redirect.
    observed = observed and record["message_pair_verified"]
    print("WEB18_PINNED_ACK " + json.dumps({
        "status": "PINNED_TEST_CHAT_OBSERVED" if observed else "PINNED_ACK_HOLD",
        **record, "conversation_pin_verified": observed,
        "same_chat_ack_roles_observed": bool(
            intact and record["unique_pinned_title"]
            and record["temporary_created"] and record["temporary_navigated"]
            and record["temporary_closed"] and record["same_chat_final"]
            and record["url_stable_for_read"] and record["main_visible"]
            and record["known_prompt_visible"]
            and record["user_role_visible"] and record["separate_ack_visible"]
            and record["assistant_role_visible"]
            and record["prompt_text_nodes"] >= 1
            and record["standalone_ack_nodes"] >= 1
            and record["message_pair_verified"]),
        "model_effort_live_verified": False,
        "task_inbox_delivery_verified": False,
        "browser_send": False, "originals_not_navigated": True,
        "raw_text_urls_credentials_not_exported": True,
        "production_unchanged": True,
    }, sort_keys=True, separators=(",", ":")), flush=True)


if __name__ == "__main__":
    main()
