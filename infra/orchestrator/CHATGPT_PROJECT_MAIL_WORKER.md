# Kernel mailbox browser worker

The trusted owner host can use `ChatGPTProjectMailWorker` with an existing
`ChatGPTProjectMailDispatch`, a gpt2 `WebAgentProfile`, and its preconfigured
`CDPBrowserPort`. Their owner/project identities and the port's exact registered
conversation are checked before opening any page. Nothing is inferred from a
mailbox body, model text or MCP-supplied URL.

`await runtime.deliver_project_mail(worker, message_id, operation_id=...)` runs
under an existing RUNNING owner task, profile lease and durable permission audit.
The worker, routes, bus and runtime must share the same TaskInbox connection and
lock. The owner host supplies verified UI model/project pins and the permitted
browser connection. This entry is not registered as a public MCP tool.

The sequence is:

1. Pin the pending gpt1-to-gpt2 message to its registered route.
2. Commit UNKNOWN_SEND before invoking the browser port.
3. Verify the selected conversation/UI and execute at most one Send.
4. Persist the observed response in private SQLite.
5. Post an idempotent result to gpt1 with `in_reply_to` pointing to the request.
6. Record REPLIED and release the destination slot.

The returned receipt contains message IDs, state and `provider_ack=false`.
Response text stays in the private database/mailbox. The original request is
not implicitly ACKed. A browser turn is not independent provider attestation.

A crash before response persistence leaves UNKNOWN_SEND and is never retried.
After response persistence, the host worker can resume publishing the stored
reply using the same deterministic request ID. Crashes after mailbox publication
cannot duplicate the result or re-run the browser. Runtime command uncertainty
continues to require host reconciliation; it is not cleared automatically.

The schema migration preserves old pending/unknown dispatch rows. A completion
column allows a replied message to release the previous single-destination slot.
Pending, uncertain and held deliveries still block subsequent sends.

Synthetic tests cover the actual SQLite writer and runtime audit, a disposable
route-fulfilled Chromium page, old-schema migration, restart and crash boundaries.
They do not contact ChatGPT or demonstrate a real GPT1/GPT2 model exchange.

Latest live inspection: the configured Browser Cloud interface exposed only
GitHub tabs. It did not expose the two registered ChatGPT conversations. The
inspection task ended without browser effects or mailbox ACK. Live operation
requires a permitted interface/session exposing those exact conversations and
a host provisioning this worker; these source changes do not deploy Netcup or
change connector permissions. Publishing a result to gpt1's mailbox does not
by itself activate a dormant source chat.
