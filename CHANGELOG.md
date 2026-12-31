# Changelog

## Unreleased

### Added

- [Visible] [Pipeline] **`MERCURY_DIGEST_ENABLED` turns the daily digest on or off.** Set it to `false` and Mercury does not build the digest, so neither the email nor the Cresset copy is sent. It defaults to `true`. To stop only the email, use `MERCURY_DIGEST_EMAIL_ENABLED`.
- [Visible] [Pipeline] **Approval prompts and flagged-message reports also go to Cresset as decisions.** When Mercury sends a rule or action proposal with Approve and Discard, or a flagged-message report with its five buttons, to Telegram, it also posts a Cresset decision with the same options, so the owner can answer wherever Cresset delivers it first. Answers return as signed POSTs to `/cresset/callback` and run the same code as a Telegram tap, and an old answer cannot approve a newer proposal. The Telegram message still goes out as before, and a failed Cresset send is logged as `cresset_mirror_failed` without affecting it. The mirror is off unless MERCURY_CRESSET_MODE is `both` and CRESSET_URL and CRESSET_MERCURY_TOKEN are set (#141).
- [Visible] [Pipeline] **The daily digest is also posted to Cresset.** After the digest email goes out by SMTP, Mercury posts the same digest as a `digest` event whose body is the plain-text email, up to 8000 characters. The fingerprint `mercury-digest-<date>` makes a retry merge into the existing event instead of creating a duplicate. A failed post is logged as `cresset_mirror_failed` and does not affect the email. The digest mirror uses the same settings as the approvals mirror (#141).
- [Visible] [Pipeline] **The dashboard System page has a select box for copying alerts to Cresset.** The new Alerts group sits beside Theme and Animations and reads and writes `/dashboard/api/settings/alerts` with `{"cresset": "off"}` or `{"cresset": "both"}`. The saved choice takes effect at once and overrides the server's starting value.
- [Visible] [Pipeline] **The owner can now choose whether Mercury also sends its alerts to Cresset.** The setting has two values: `off` sends to Telegram and the digest email only, and `both` adds a copy to Cresset. Read it with `GET /settings/alerts` and change it with `POST /settings/alerts` and a body of `{"cresset": "off"}` or `{"cresset": "both"}`, each with the `X-Mercury-Secret` header, or go through the dashboard proxy at `/dashboard/api/settings/alerts`. The choice is saved in `/data/alert_settings.json` and overrides `MERCURY_CRESSET_MODE`, which now only supplies the starting value when nothing is saved, and mirroring still needs the Cresset URL and key to be set.
- [Visible] [Pipeline] **The Cresset mirror stays off while the backend test suite runs, even when the environment holds the address and key of a working Cresset hub.** A run counts as a test run when unittest or pytest starts it, and only a test that sets `MERCURY_CRESSET_ALLOW_UNDER_TEST=1` turns the mirror on. Before this change, a test run on a machine with those variables posted fixture prompts to the owner's hub as decisions, and 113 of them had piled up there.

### Changed

- [Visible] [Pipeline] **In `cresset` mode, proposals now go to Cresset alone, as a decision with Approve and Discard buttons.** Telegram gets the proposal only if Cresset does not accept it. The Cresset copy leaves out the conversational sentence that comes before the proposal in Telegram, and it cannot take a free-text reply. Clarifying questions and the results of actions still go to Telegram.
- [Visible] [Pipeline] **Daily digest email can now be turned off independently of the configured Cresset digest; it remains on by default.**

- [Visible] [Pipeline] **When the guard strips the whole insights paragraph, the digest now shows "This window's figures are in the breakdown tables below." in place of a paragraph of raw counts.** The old fallback repeated the message, bounce, and action counts already shown in the stat cards and breakdown tables, and it skipped the guard. The new text names no figure or comparison and goes through the same guard, and a violation in it is logged as a warning. The "ran ahead of" matcher now covers run, runs, ran, and running and requires a counter such as messages, bounces, or rules as its object, so "ahead of schedule" stays in the email.

### Fixed

- [Visible] [Pipeline] **A stalled mail host now sends one Telegram alert instead of one alert per failed delivery.** When ForwardEmail's IMAP server stopped answering, every retry of every held message failed and each one sent its own "Mercury could not deliver an accepted message" alert, so a single stall produced a stream of identical pages. Mercury now alerts on the first failed delivery, stays quiet about repeats, and repeats the alert every 6 hours if the stall lasts that long. The first message to reach the mailbox afterward sends one "Mercury is delivering mail again" message with the length of the stall and the count of failed attempts. Mail that never touches the mailbox, such as a rejection, does not end the stall. The mail host still receives 421 for each undelivered message and retries it, so no message is lost; this change affects alerts only. Rebuild the backend container to pick this up.

- [Visible] [Pipeline] **The digest's insights paragraph now loses a ranking claim even when the same sentence also says "at least" or "at most".** Before this fix, any bound in a sentence switched off the rank check for the whole sentence, so a paragraph with three forbidden claims could reach your mailbox. A bound now covers only the comparison it qualifies, and a share of the same kind only where the bound is attached, so sentences that state a bound and nothing more still appear. The guard also catches phrasings it used to miss, such as "ran ahead of", "split evenly", "the remainder" used as a claim ("the remainder of the window" still passes), a comparison of how spread out two breakdowns are, and a conclusion about how Mercury's own pipeline runs.

- [Visible] [Pipeline] **A dependency outage now sends one Telegram alert instead of one alert per failed ingest attempt.** When a service Mercury depends on was down, such as the prompt-injection classifier on its direct address, every ingest call failed and the mail host retried each message about four times, and each failure sent its own "Mercury pipeline error" alert, so one email produced about four alerts. Mercury now starts an outage on the first failure of a kind and sends one alert, it logs repeats with the same exception class and host as warnings without alerting, and it treats a different kind of failure as a separate outage. The first message to complete the pipeline afterward sends one "Mercury pipeline is working again" message with the outage length and the count of failed attempts. An outage that lasts longer than 6 hours repeats its alert once every 6 hours, so nobody can miss it. The mail host still receives 421 for mail that Mercury must deliver itself, so the host retries those messages and none is lost; this change affects alerts only.

## [1.5.0] - 2026-11-19

### Added

- [Visible] [Pipeline] **Mercury now builds rule proposals through the judge's long background call, so slow instruction turns no longer die at the gateway timeout.** Proposals from the Thunderbird flag popup and Telegram replies to a proposal run in a background task, yet they called the judge's blocking `ask`, which the gateway ends with a 504 near 290 seconds; an instruction turn that needed about 8 minutes on 2026-11-19 failed twice and produced only an error message. The proposal task now waits on `ask_long` for up to 1620 seconds, falls back to `ask` when the judge has no long call, and retries once after a transport error or a 502, 503, or 504 response, while a reply the judge reports as failed or a job that never answers gets no retry. The ingest path does not use this call, because it must answer the mail host quickly (#137).
- [Visible] [Thunderbird] **The Thunderbird flag popup no longer reports a failure while a rule proposal is still being built.** Previously, `/rules/propose` built the proposal while the request stayed open, and the judge's agent turn can take several minutes, so Cloudflare closed the connection after 100 seconds, the popup stayed on "Sending..." and then reported a failure, and the proposal could still arrive on Telegram afterward. The endpoint now checks the secret, reads the instruction and the attached messages, answers `{"ok": true, "status": "queued"}` at once, and builds the proposal in a background task that sends it to Telegram for approval, with any failure in that task still sent to the notifier as "Mercury rule-proposal error" and logged. After a queued answer the popup shows "Sent to Mercury. The proposal will arrive on Telegram when it is ready.", and when the server answers with something that is not JSON it shows the HTTP status instead of a parse error and re-enables the Send button. The response no longer carries the `rule` and `action` fields, and older popups keep working because they show "Sent to Mercury." when neither field comes back (#137).
- [Visible] [Pipeline] **The `judge_unavailable_for_review` event now records how the language-model judge failed and how long the call ran, and the judge prompt sets a time budget.** The event lists the exception type, the HTTP status code when the failure is an HTTP error, and the seconds elapsed since the call began (for example `HTTPStatusError status=504 elapsed=287.4s`), and the event for an unreadable reply records elapsed seconds too. Previously the event recorded only the exception type, so a timeout, a 504, and a refused connection looked the same. The prompt for this review now gives the judge a budget of about 150 seconds (`JUDGE_REVIEW_BUDGET_SECONDS` in `backend/app.py`) and tells it to abandon a web lookup that stalls or times out and to answer in the required format from the evidence it already has instead of retrying. The wait for the judge is unchanged because the mail host waits on the verdict, and the message's reasoning still says the classifier decided alone (#133).
- [Visible] [Filtering] **Mercury now delivers a message the classifier would reject when the judge returns LEGIT with disposition 250 and the sender passes the authentication and injection checks.** Previously a classifier reject overruled by the judge stayed held at 421 unless the judge quoted one of the recipient's standing accept rules word for word (issue 88), and judges that reasoned correctly without copying a rule left genuine mail held: a review of 38 held messages on 2026-11-14 found about 20 genuine ones, including Walmart pickup and delivery notices, a payment-platform sign-in alert, a tax-software renewal notice, and credit-bureau and HSA notices. The LEGIT path delivers only when the sender passes DMARC aligned with its From domain, the injection screen says SAFE, and the classifier's credential-or-payment and injection signals are below their thresholds, and any one condition failing keeps the hold. The reasoning line names whether the rule path or the LEGIT path delivered the message. The judge also receives the computed sender domain, how the recipient was addressed, and whether the merchant name in an rpgm.tools alias (such as `aaron-walmart@rpgm.tools`) appears in a label of the sender's domain, without the address itself.
- [Visible] [Pipeline] **Mercury now logs a `judge_unavailable_for_review` event when the language-model judge gives no usable answer.** Previously, if the judge could not be reached or answered without a usable verdict and an explicit disposition line, Mercury kept the classifier's decision silently, so a genuine message could be held with no judge opinion and no trace. The event now goes to the admin log, and the message's reasoning gets a sentence saying the classifier decided alone.
- [Visible] [Pipeline] **Mercury now strips padding and hidden html from what the classifier and judge read, and the daily digest guard keeps sentences where a negation comes before the claim word.** Genuine marketing and notice mail used to reach the judges looking blank or truncated and was deferred as UNSURE, and the digest guard dropped a compliant sentence because it saw the word explaining inside "without explaining". The judges' input now has invisible padding characters such as soft hyphens and byte order marks removed, along with hidden html such as display:none, and a plain text part counts as a stub by words (40 or fewer next to html with three times as many) instead of by characters. URLs over 160 characters are shortened to host plus a short path for the classifier and judge only, so the saved content and link filter still see the full URL, and content that still exceeds the window (4000 characters for the classifier, 6000 for the judge) is cut at a word boundary and ends with a [Content truncated] marker. The digest guard now ignores a claim word when a negation cue such as no, not, never, without, or cannot sits in the same clause within the five words before it, while a claim after a comma, "but", or "however" is still dropped.
- [Visible] [Pipeline] **Mercury now checks the digest's insights paragraph against all six sentence kinds its prompt forbids, up from two.** The old check caught rankings of counters and claimed relationships between them, so trend claims, inferred causes, maintenance advice, and restated figures reached the email unchecked. A sentence now gets dropped when it describes a change over time ("spiked", "up from yesterday", "than usual"), names a reason ("stems from", "attributable to"), or gives advice ("should", "consider", "prune"). It also gets dropped when it repeats two or more figures the digest already shows, such as the message count, hard bounces, or verdict counts, with 0 and 1 ignored. The remaining sentences stay. If none are left, the digest uses a plain paragraph built from the statistics. A sentence that mentions no counter passes untouched, as does "nothing unusual stands out." The backend log records each dropped sentence with its reason, for example "trend claim" or "restatement of the tables." Pull and rebuild the backend container to pick this up.
- [Visible] [Pipeline] **Mercury reaches the prompt-injection classifier and Laya through the Cogitator gateway, which fails over between nodes.** Both checks used to call one engine port on one node (port 8009 for the classifier, 8010 for Laya), and on 2026-11-09 the classifier check failed with a connection error when Bilbo's classifier did not come back after a restart. COGITATOR_GATEWAY_URLS lists the gateway base URLs in the order to try them, and COGITATOR_MERCURY_KEY is sent as a bearer token. A connection error, a timeout, a 5xx answer, or a 401, 403, or 404 from a gateway moves to the next endpoint. The direct URLs in PROMPT_INJECTION_CLASSIFIER_URL and LAYA_URL stay last in the list, and PROMPT_INJECTION_CLASSIFIER_URL now accepts several comma-separated URLs. A failed endpoint is skipped for 30 seconds unless every endpoint has failed. When every endpoint fails, the classifier raises the last error and the same alert fires. With either setting empty, only the direct URLs are used. To pick this up, set both values in the backend .env, then pull and rebuild the backend container.
- [Visible] [Pipeline] **Mercury now keeps held (421) and rejected (550) messages for 30 days so corrections on the Review page can train the classifiers.** Their text used to be discarded, so a correction on the dashboard Review page could not become training data, even though the 38 held messages reviewed on 2026-11-14 included about 20 genuine ones. The backend stores the redacted text, computed sender facts, and the structured classifier's raw answers on its own host, outside the dashboard database, and stores nothing for accepted messages or for messages whose text is already gone. Marking a message right or wrong on the Review page makes its row permanent and records the intended outcome (deliver, block as spam or phishing, or hold), undo clears it, and the page shows how many rows are labeled and how many held messages are kept. Labeled rows export in the Laya import format (pilot mercury_screen) from the new Download training rows link to train the local Laya model, because hosted Jev cannot be trained, and they also guide the wording of the classifier questions and rules.

## [1.4.0] - 2026-11-08

### Added

- [Visible] [Pipeline] **Proposal cards on the dashboard's Briefing page that hold a semantic rule now have a Preview the rule button, which shows what the rule would catch among recent saved messages.** Pressing the button runs the rule against the 25 newest saved messages, and the card then shows how many the rule would catch and lists each one by sender domain and subject. Each message gets the same rule-match question the live pipeline asks, with the proposed rule added to the existing rules. A message counts as caught only when the new rule is the one chosen at or above the confidence a rule needs to decide alone. Messages the judge could not answer are counted separately and shown as "could not be checked". A preview saves nothing, delivers nothing, and changes no message. Each press costs one judge call per saved message, up to 25, so the preview runs only when the button is pressed and takes up to about a minute. The preview reads the saved copy of each message and skips messages that have no saved copy. The preview also needs the structured judge turned on. If the structured judge is off, the card says the preview did not run. To pick this up, pull and rebuild the backend container, then run npm run deploy in worker/.

## [1.3.0] - 2026-11-08

### Added

- [Visible] [Pipeline] **The dashboard's Briefing page lists every proposal waiting on Approve or Discard, with Approve and Discard buttons that work when the Telegram relay plugin stops forwarding taps.** Before this page, a proposal stayed stuck until the relay was fixed. The page shows the same list as the Telegram cards. Each card shows the instruction that started the proposal, the sender list entries and semantic rules it would add, any action that would run after approval, and how long ago it was proposed. The buttons run the same code as the Telegram buttons, so approving on the page adds the same changes and runs the same action. A proposal already decided in Telegram or on the page is refused with a message and does not run twice. The page sits behind the dashboard's existing Cloudflare Access sign-in. The Worker adds the backend's shared secret, and the secret never reaches the browser. The Open count on the Briefing page now includes waiting proposals. To pick this up, pull and rebuild the backend container, then run npm run deploy in worker/.

## [1.2.1] - 2026-11-08

### Added

- [Visible] [Pipeline] **Mercury monitors the Telegram relay plugin and reports when Approve and Discard taps stop arriving.** Every 5 minutes the plugin sends a heartbeat stating whether its handler runs first in its group, whether the gateway holds the relay secret, and how many updates it has seen. Mercury sends a Telegram message when the heartbeat is missing for 20 minutes or reports a problem, sends another on recovery, and ignores gaps for 30 minutes after a backend restart. The plugin now uses its own handler group (101), so another plugin's catch-all handler cannot block taps as it did from 2026-10-25. To pick this up, rebuild the backend container, copy gateway/telegram_relay_plugin/ into the gateway's plugins folder, and restart the gateway.

## [1.2.0] - 2026-11-08

### Added

- [Visible] [Pipeline] **An unsubscribe skipped as unsafe now offers a semantic block rule next to the sender-domain blacklist entry.** The rule is one plain sentence describing the mail, such as marketing from one company on any sending domain, and it is stored with disposition 550. If the judge drafts nothing usable, or the rule fails the self-test against the flagged message, only the blacklist is offered. Both changes share one Approve/Discard card and apply only on approval. A benign FAILED offers nothing. The Unsubscribe button on Telegram briefs gets the same offer. An instruction that adds a fallback now proposes only the unsubscribe. Rebuild the backend container to pick this up.
- [Visible] [Pipeline] **Mercury can push accepted newsletters to Juhandu, a self-hosted feed reader, where they appear as reader items.** The push is off by default. To turn it on, rebuild the backend container and set `MERCURY_JUHANDU_PUSH`, `MERCURY_JUHANDU_URL`, and `MERCURY_JUHANDU_TOKEN`. Failed pushes are retried from an outbox file for up to 24 hours and never delay delivery.
- [Visible] [Dashboard] **The Review page can be filtered to one outcome.** Chips above the sample (All, Accepted, Deferred, Rejected) narrow both the sample and Recently reviewed to a single outcome, so you can work through one result at a time. The choice stays in the page address, so a reload or a shared link keeps it. Redeploy the Worker to pick this up. (#91)

- [Visible] [Dashboard] **You can change or undo a review label.** A misclick on the Review page is no longer final. Your 50 newest labels show under Recently reviewed, where you can pick a different answer or press Undo to put the message back in the sample. Redeploy the Worker to pick this up. (#89)

### Changed

- [Visible] [Extension] **The Unsubscribe quick-action now adds a fallback sentence asking for a semantic filter.** It fills in "Unsubscribe me from <sender domain>. If unsubscribe is unavailable find an appropriate semantic filter to block these safely." Nothing is blocked up front, because a rule is offered only after the unsubscribe proves unsafe and still needs approval. Install the next extension release to get it.

- [Visible] [Pipeline] **The browsing agent has a three-minute run budget.** The gateway's agent now runs at medium reasoning and gets a wrap-up notice at 144 seconds, so a saved unsubscribe is reported instead of re-checked. Update the gateway's launch command to pick this up.

- [Visible] [Dashboard] **Labeling a deferred (421) or rejected (550) message "Should be accepted" on the Review page delivers it to your inbox right away.** It goes through the same delivery as the Deliver + whitelist button on a Telegram report, minus the offer to whitelist the sender, and a note on the page says whether the message arrived. Every deferred message now keeps a sealed copy for seven days, whether or not it sent a Telegram report. A rejected message keeps no copy, so its note says nothing was delivered, and the label is saved anyway. Once a deferred message is delivered this way it also counts as accepted, so when the mail host retries it, the retry does not land in your inbox a second time. Redeploy the Worker and rebuild the backend to pick this up. (#89)

- [Visible] [Dashboard] **The Review page sample is sorted newest first.** Every message in the sample now sits in one list by the time it arrived, whatever its outcome, so it reads in the same order as Recently reviewed. Before, rejected messages came first, then accepted, then deferred, with no order inside each group. The messages are still chosen at random for each outcome. Redeploy the Worker to pick this up. (#89)

### Fixed

- [Visible] [Pipeline] **A brief IMAP connection hiccup at the mail host no longer fails delivery or sends a Telegram alert.** Mercury delivers accepted mail into the mailbox over IMAP, and ForwardEmail's IMAP server sometimes drops, refuses, or stalls a new connection, then answers normally seconds later. One such hiccup used to fail the delivery after a 45-second wait. Mercury then answered 421 and sent a Telegram alert about an accepted message it could not deliver, though the mail host's retry delivered the message minutes later. Delivery now makes up to three attempts at connecting, logging in, and checking for an existing copy of the message, with a short pause between attempts. MERCURY_IMAP_PREPARE_ATTEMPTS sets the attempt count (default 3) and MERCURY_IMAP_RETRY_PAUSE_SECONDS sets the pause (default 3). The append runs at most once per call, so a message cannot be stored twice, and a refused login is not retried. Deliveries now run one at a time, because a burst of mail opened several connections at once and the host refused some of them. A first failed delivery is only logged, and the Telegram alert goes out only when the mail host's retry also fails. Rebuild the backend container to pick this up.

- [Visible] [Pipeline] **Rule proposals now ask the agent gateway a second time after a timeout or gateway error.** A rule proposal (the instruction flagged in the Thunderbird extension) asks the agent gateway to interpret it. When the gateway timed out (504), could not be reached, or answered 502 or 503, the proposal failed and sent a "rule-proposal error" Telegram alert. That happened once when the machine running the gateway stalled for several minutes. A proposal now asks the gateway once more after one of those failures and reports an error only if the second ask also fails. Judging incoming mail still makes a single judge call, because it has to answer the mail host quickly. Rebuild the backend container to pick this up.

- [Visible] [Digest] **The insights paragraph in the daily digest now reports only what the stats show.** It no longer describes trends, causes, or maintenance advice, ranks counters against each other, or claims that one counter explains another. If every sentence is removed, the digest shows a plain summary built from the stats.
- [Visible] [Pipeline] **Accepted mail is no longer appended to the mailbox more than once.** The mail host's IMAP server sometimes aborts or times out an APPEND and still commits it, sometimes minutes later, so a retry stored a second copy, and one three-week scan found 12 Message-Ids with two to five copies. Delivery now searches the mailbox for the Message-Id before every APPEND, waits 5 minutes after a failed attempt before trying again, and gives IMAP connections a 45 second timeout (`MERCURY_IMAP_TIMEOUT_SECONDS`). Rebuild the backend container to pick this up. (#95)

- [Visible] [Pipeline] **A slow approved unsubscribe no longer shows up as a failed decision.** Mercury now hands the browsing task to the agent gateway as a background job and checks on it for up to 27 minutes. If the agent never reports back, Mercury treats the unsubscribe as done and says so; only an error or a failure the agent reports counts against it. The browsing prompt also tells the agent to stop at a page that says the change was saved. Rebuild the backend and redeploy the gateway to pick this up.

- [Visible] [Pipeline] **An approved unsubscribe from a sender that supports one-click unsubscribe is now sent by Mercury itself, and the browsing agent no longer takes a blank or off-topic page as the result.** On real Fandango mail, the agent opened the List-Unsubscribe link as an ordinary page and went wrong three ways: a JavaScript preference center that had not drawn yet came back FAILED although the opt-out was already recorded, the SMS sign-up page shown after the opt-out came back SKIPPED_UNSAFE, and the second listed route, a preference center with an "Unsubscribe from all" button, was never tried. When a message declares RFC 8058 one-click support and its HTTPS List-Unsubscribe link is on the sender's own domain, Mercury sends the one-click POST, and an accepted answer is recorded as UNSUBSCRIBED without starting the agent. If the POST is refused or fails, or the route is on another domain, the agent runs as before, and it now waits for a blank page to load, treats a preference center as a normal unsubscribe, skips a page that has nothing to do with unsubscribing, and tries every listed route before it reports FAILED. Rebuild the backend to pick this up. (#90)

- [Visible] [Pipeline] **Mail from an authenticated sender that matches a standing accept rule is delivered instead of held when the classifier calls it phishing.** Real Walmart order and delivery messages were held at 421 and paged Telegram as URGENT because the classifier read them as impersonation. The accept rule now wins when the judge names it by its exact text, the sender passed DMARC, the injection screen did not flag the message, and the classifier scores credential or payment requests and injection attempts below 0.70. If any of those fails, the message is still held. Redeploy the backend to pick this up. (#88)

- [Visible] [Digest] **The daily digest is delivered even when the mail it quotes contains a blocked hostname.** ForwardEmail rejected any digest with a hostname on Cloudflare Family DNS's block list, and the rejected digest was lost for the day. Hostnames in quoted mail and in the insights paragraph now appear as host[.]tld, and when a 554 reply still names a hostname, that hostname is defanged and the digest is sent again, for up to ten hostnames. Redeploy the backend to pick this up. (#87)

## [1.1.1] - 2026-10-11

### Changed

- [Visible] [Dashboard] **The dashboard page at the site root now needs a Cloudflare Access sign-in.** A visitor without a valid session goes to `/dashboard/login` and returns to the page after signing in. The script, styles, fonts, icons, manifest, and service worker stay public because a phone fetches them without the login cookie and they hold no mail data. A request to `/` that does not ask for HTML still gets a plain OK, so health probes keep working, and `/healthz`, the webhook, and the Access application's `/dashboard*` scope are unchanged.

- [Visible] [Dashboard] **Brighter app icon.** The old winged letter looked too dark on a phone home screen, so the new one uses lighter colors.

### Fixed

- [Visible] [Dashboard] **A phone or browser no longer shows a blank "OK" page at the site root after an update.** On its first install, the dashboard's service worker could store the plain OK answer in place of the page. The service worker now asks for the page explicitly and keeps only a real HTML page, so it never stores a redirect to the Access sign-in either.

- [Visible] [Dashboard] **Add to Home Screen on an iPhone now shows the app icon.** Before this fix, Safari could leave a plain letter tile in its place. The page carries the touch icon and the favicon inline, and `/favicon.ico`, `/apple-touch-icon.png`, and `/apple-touch-icon-precomposed.png` at the root return real images where they used to answer with a plain "OK". The icon link also names its 180 pixel size. A phone that already tried to install the app can keep showing the tile until Safari's website data for mercury.rpgm.tools is cleared (Settings, Apps, Safari, Advanced, Website Data). After that, the icon can be added again.

## [1.1.0] - 2026-10-11

### Added

- [Visible] [Pipeline] **Bcc mail forwarded in from a personal address now gets a verdict report that carries the recipient's address.** Mercury used to read only the `To` and `Cc` headers, so this mail had no address and an unsubscribe from its report card could not fill in a confirmation form. It now also looks in `X-Original-To`, `X-Forwarded-To`, `Delivered-To` and `X-Envelope-To`, and in the for clause of a `Received` line, wherever a forwarding hop left the address. Only an address listed in `identities.json` counts, so a list address, a third party or the forwarding alias is never picked. Mail whose headers hold no such trace still has no address. Redeploy the backend to pick this up. (#82)

- [Visible] [Telegram] **The Telegram card for a proposed unsubscribe now shows which address it will run for.** An "Address to unsubscribe" line names the recipient address, or says none was found and that a form asking for one will fail, so a missing address shows up before Approve is pressed. The prompt sent to the browsing agent now starts with the request to unsubscribe that address. Redeploy the backend to pick this up. (#81)

- [Visible] [Dashboard] **The dashboard opens at the site root and installs as an app.** It lives at https://mercury.rpgm.tools/, and /dashboard and /dashboard/login redirect there. The API paths are unchanged. Installed, it gets a home-screen icon with a winged letter and runs as a standalone app. Offline, it opens from a cache and shows only the last 24-hour counts.

- [Visible] [Dashboard] **The dashboard has a phone layout.** A bottom tab bar switches between Briefing, Activity, Review, and More, with a badge for open items. Message rows show as cards, message detail opens as a bottom sheet you can swipe away, and pulling down refreshes.

- [Visible] [Dashboard] **The Briefing home page leads with what needs you.** Open action items and the review sample come first, as letters with Mark done and Open message buttons. The 24-hour counts, recent decisions, categories, and trends follow.

### Changed

- [Internal] [Telegram] **The `/telegram/relay` endpoint now answers the forwarder right away and handles the tapped button or reply as a background task.** Before, it answered only after the whole handler finished. An approved unsubscribe or mailbox action can keep the browsing agent busy for a minute or more, so the forwarder gave up after 30 s and logged a relay timeout while the action was still running, even though its result still reached Telegram. A failure in the background task is logged. Redeploy the backend to pick this up. (#83)

- [Visible] [Dashboard] **The dashboard has a new look and theme controls.** The Courier's Desk style uses warm ink and brass, with Fraunces and Alegreya Sans fonts served from the dashboard itself. A theme button cycles through follow the device, light, and dark. A new Animations setting under System follows the device's reduced-motion preference unless you set it.

- [Internal] [Dashboard] **The dashboard page is now static files served by the Worker.** The source in worker/ui builds into worker/public with `npm run build`, which `npm run deploy` runs first. The Worker serves only an allow-listed set of paths, under a strict content policy with no inline script or style. The page and its files need no Access login, while /dashboard/api/* still does. An expired Access session shows a sign-in link instead of a failed load. GET / still answers a plain "OK" unless the request accepts text/html, and /healthz is new. The daily digest links to the root.

### Fixed

- [Visible] [Telegram] **A brief proposal now lists any domain from the request that it leaves out.** A request naming paypal.com and gog.com could come back as a whitelist proposal for paypal.com alone, and after that proposal was approved, gog.com kept being soft-deferred with nothing on the card to show it had been dropped. When a proposal changes a sender list, any domain named in the request, the new message, or the question it answers that no proposed selector covers now appears in the card's caveat, with a prompt to reply and give it a disposition. Domains that appear only in the flagged message are not checked. Redeploy the backend to pick this up. (#85)

- [Visible] [Pipeline] **Mail whose plain-text part is only a placeholder is now judged on its html content.** Some marketing platforms put a line such as "Plain text version not available" in the text part, and Mercury passed that line to the classifier and the judge instead of the html, so they saw little more than the From line and the subject. A newsletter whose subject was a promo code with a 24-hour expiry read as an account-security scare, came back UNSURE, and was soft-deferred and paged as URGENT on every delivery, even after its sender was approved. A text part that is empty, a placeholder, or under 80 characters beside an html part at least three times longer is now replaced with a plain-text rendering of the html, with scripts and styles dropped and links kept as "label (url)". A real text part is used as before. Html-only mail is judged as rendered text rather than as raw markup cut off at 6000 characters. Flagging from Thunderbird through `/rules/propose` reads the body the same way. Redeploy the backend to pick this up. (#84)

- [Visible] [Pipeline] **An unsubscribe whose route passed the domain check no longer fails before the agent visits it.** The unsubscribe prompt told the browsing agent to post its own progress updates to Telegram, and the execution session has no way to send them. An agent that took this literally stopped and returned FAILED, as an unsubscribe from a Mailchimp-hosted list did. The prompt now says the backend sends those updates and that being unable to send them is no reason to stop. The backend still sends the "working on it" message before it calls the agent. Redeploy the backend to pick this up. (#80)

## [1.0.1] - 2026-10-07

### Added

- [Internal] [Filtering] The structured judge asks two more yes/no questions, `unwanted_by_recipient` and `dangerous`, kept apart because a message can be the first without the second. The `judge_comparisons` detail now carries the verdict, category and signal probabilities under `_structured`, so a low top-label confidence can be read back as the split it was. A backend that does not answer the new questions leaves the review gate where it was. (#78)

- [Internal] [Filtering] `LAYA_URL` accepts several comma-separated endpoints and uses the first healthy one. A server that does not answer, answers 503, or reports busy or not ready on `GET /load` is passed over for 5 s, or 30 s if it could not be reached, and a 4xx answer is not retried on the next server. (#77)

### Changed

- [Visible] [Filtering] With the structured judge authoritative, the language-model judge now decides every message the structured judge does not clear, and its disposition is enforced. Before, the structured decision won and the judge was only quoted as a dissent, so a romantic solicitation the judge would have bounced was deferred when the verdict scored 24% PHISH and threat evidence landed on the 2.0 cutoff. The judge receives the structured findings, including the probability behind each label. It cannot turn a structured 550 into a 250 (the message is deferred), and a reply without a disposition line decides nothing. Accepted mail with unwanted or dangerous probability at 0.40, threat evidence at 1.0, or a SPAM or PHISH verdict at 0.25 now goes to the judge as well; `MERCURY_REVIEW_UNWANTED`, `MERCURY_REVIEW_DANGEROUS`, `MERCURY_REVIEW_SEVERITY` and `MERCURY_REVIEW_LEAN` set those bars. (#78)

### Fixed

- [Visible] [Thunderbird] **An unsubscribe flagged from Thunderbird now carries the recipient's address even when no identity on the account matches the message headers.** The popup also sends every address in the Delivered-To, X-Original-To, To and Cc headers as `recipient_candidates`, and when its own identity match comes back empty, the backend picks from those: an rpgm.tools address first, then any other known alias of the mailbox owner. The personal-address forwarding alias is never picked, because it only names a hop the mail passed through on its way in. With no qualifying address, the unsubscribe agent still reports that it has none instead of guessing. Before, mail sent to a catch-all alias or forwarded in from a personal address matched no identity, so the brief carried no address and the unsubscribe stopped. Install the new extension build and redeploy the backend to pick this up. (#79)

- [Visible] [Filtering] Flagging a message with a note that it is fake or unwanted, or with a question about whether Mercury can catch messages like it, now proposes a rule for approval instead of only answering. Proposed content rules are written from signs in the message itself, and a rule proposed with no message attached is no longer tested against the placeholder text. (#76)

## [1.0.0] - 2026-09-27

### Added

- [Visible] [Dashboard] Each sender-list entry, pattern and content rule on the Policy view shows how many messages it decided in the last 90 days and when it last did. An entry with no hits is marked, so a rule that no longer fires is easy to spot. (#75)

- [Visible] [Dashboard] A Preview button on the sender-list and pattern forms runs the entry against the last 90 days of mail before it is added, and says how many messages it covers and how many would have been decided differently. Content rules are not previewed, since only the judge can say whether one applies. (#75)

- [Visible] [Dashboard] A Review view draws a random sample of recent accepted, deferred and rejected mail for marking right or wrong, and shows the error rate for each outcome from those labels. Removing a rule from a message's panel also marks that message wrong, counted apart from the sample. Apply `worker/schema.sql` for the new `review_labels` table. (#75)

- [Visible] [Dashboard] Activity has a search box for sender and subject, which the / key jumps to, plus buttons that filter by outcome. A percent sign or underscore in a search matches literally.

- [Visible] [Dashboard] A pill in the header says whether mail is flowing and turns red when the latest delivery to the mailbox failed. The System view lists when the last message arrived, the last delivery, the last failed delivery with its error, and the last retention sweep. The Overview splits the last 24 hours into accepted, deferred and rejected mail and counts failed deliveries.

- [Internal] [Filtering] A second structured-judge backend, configured with `LAYA_URL`: any server that accepts the same `/v1/systemone` request, such as a self-hosted open-weight model. It answers every message in the background and decides nothing. It takes 4 to 8 s for the full question set against about 0.3 s for the primary, so no message waits for it except during a failover. Each pair of answers is appended to `/data/laya_shadow.jsonl` (answers only, never message content), and `backend/laya_shadow.py` refits a calibration from them at startup and every six hours in a separate process. The primary's answers are the soft targets. Nouls get Platt scaling, while verdict, category and severity get a temperature plus a per-option bias, which can correct a systematic confusion such as PHISH read as SPAM. Confidence is recomputed the way the primary defines it, so the thresholds in `verdict_policy.py` carry over. Readiness is scored out of fold on dispositions: 50 rows, 95% agreement with the primary, and at most 1% bounces of mail the primary did not bounce. With `LAYA_FAILOVER=true` and a ready calibration, a primary outage is decided by the calibrated backend instead of the language-model judge. `GET /laya/status` reports the metrics. (#62)

- [Internal] [Filtering] A Deliver, Soft-bounce or Hard-bounce tap on a Telegram verdict report is recorded against that message's shadow row as a human label, and the readiness metrics report both backends' accuracy on those labels. (#62)

- [Visible] [Filtering] A semantic rule proposed in a Telegram brief is tested against the brief's own message before it is shown for approval, using the pipeline's own rule-match question. A rule that would not fire, that fires below `MERCURY_RULE_CONFIDENCE`, or that loses to an existing rule gets a caveat saying so, with the number. (#55)

- [Internal] [Filtering] A fourth provider seam,
  `backend/providers/structured_judge.py`, answering the judge's
  classification questions as typed values with calibrated probabilities. It
  runs alongside the judge on the same message and logs a `judge_comparisons`
  row whenever the two disagree. Agreement is not logged. Gated behind
  `STRUCTURED_JUDGE_ENABLED`, and decides nothing until
  `STRUCTURED_JUDGE_AUTHORITATIVE` is set too. The judge still writes the
  reasoning sentence; this seam's model generates no text. Standing rules are
  selected by id, so a paraphrased or invented rule cannot reach the policy.
  Apply `worker/schema.sql` first.

- [Internal] [Filtering] `backend/sender_facts.py` computes the sender's TLD,
  whether it is a foreign country code, and how the recipient was actually
  addressed, and hands them to the structured judge as observed facts. Two
  standing rules previously asked the classifier to decide these, which is a
  model guessing at a string comparison; both have been retired. Neither became
  a deterministic bounce: a Bcc has no visible recipient by design, and
  `_classify_recipient()` returns nothing whenever the webhook payload lacks
  usable To/Cc data, which is true of 564 of 570 accepted messages in the log.
  A foreign TLD likewise catches a Japanese support desk as readily as a spam
  campaign. Measured across four representative messages, supplying the facts
  changed no disposition; the retirement of the rules is what mattered.

- [Internal] [Filtering] The structured judge retries once on 429 and 529
  rather than falling straight back to the judge alone. A real 529 from the
  service was observed during development.

- [Internal] [Filtering] `backend/verdict_policy.py`, holding the thresholds
  that turn a structured verdict into a disposition and an alert level. Each
  one is overridable by environment variable. Accepting is the default and
  nothing has to earn it: only a confident SPAM or PHISH verdict, threat
  evidence at or above `MERCURY_DEFER_SEVERITY`, or a lean toward one of those
  above `MERCURY_DEFER_CONFIDENCE` moves a message off 250. Confidence is not a
  legitimacy score, and requiring it before accepting mail held 44 of 45
  messages this mailbox had really accepted: a bank statement notice, a credit
  alert and a newsletter all sat between 0.50 and 0.60, because phishing
  imitates exactly those. The severity cutoff sits above everything those 45
  produced, the highest being 1.81. An accepted message can no longer page
  Telegram under any combination of signals.

- [Visible] [Dashboard] The Recent activity and Hard bounces tables gained a
  Recip. column showing how the message was actually addressed: `R` (an
  rpgm.tools address visible in To/Cc), `F` (a personal address that
  forwards into rpgm.tools visible in To/Cc), `r` (Bcc'd straight to an
  rpgm.tools address), or `f` (Bcc'd on a personal address before it was
  forwarded in). A tooltip on each badge names the exact matched address and
  which header it was found in, or which envelope alias the message arrived
  on for a Bcc. Computed at ingest time from ForwardEmail's own parsed
  To/Cc fields and its webhook session recipient; only applies to messages
  ingested from here forward.

- [Visible] [Filtering] Blacklist entries can now be regex patterns, in
  addition to exact addresses and domains. A pattern is matched full-string
  against the sender domain only, is validated (compiled) when it is added,
  and is checked only after all three exact sender lists find no match, so
  an exact whitelist or greylist entry always takes precedence over a
  pattern that would otherwise also catch that domain. Covers rotating spam
  campaigns that share a domain-naming shape (a random numeric prefix plus
  a word before the TLD) without needing a separate blacklist entry per
  domain. A pattern can only bounce (550), never greylist or whitelist.

- [Visible] [Filtering] The open-ended brief judge can now propose a
  BLACKLIST_PATTERN change alongside SENDER_LIST, for a recipient describing
  a rotating spam domain shape rather than one sender. Same validation and
  precedence rules as a dashboard-entered pattern.

- [Visible] [Thunderbird] The flagging popup gained four quick-action
  buttons above the instruction box - Unsubscribe, Bounce Domain, Bounce
  Pattern, and Custom - each filling in a starting instruction from the
  flagged message's own sender that the recipient can still edit before
  sending. All four go through the same instruction box, submission, and
  Telegram approval flow as typing one by hand (v0.3.6).

- [Visible] [Thunderbird] The flagging popup's flagged-message text gained
  an (x) to remove it from the request, for an instruction that is a
  standing policy change rather than about that particular email. Unsubscribe
  and Bounce Domain are disabled once removed, since both need a real
  sender; Bounce Pattern and Custom keep working (v0.3.7).

- [Visible] [Thunderbird] Composing a new message, or forwarding one, now
  pops up a small prompt asking which username to send as (default: the
  account's own username), combined with the domain to form the From
  address. Replying instead sets the From address automatically, with no
  prompt, to whichever domain alias the original message was actually sent
  to, falling back to the same prompt when no such alias can be found in the
  original's headers. The account's own bare inbox address is never used as
  an outgoing From (v0.3.9).

- [Visible] [Dashboard] A message bounced by a blacklist pattern now names
  the pattern in its reasoning and saves it as the message's triggered
  rule, so the existing "Reverse this rule" button on a hard-bounce's
  detail view removes the pattern too, the same way it already removes a
  bad semantic rule.

### Changed

- [Internal] [Thunderbird] Mercury has one version for the backend, the Worker, the gateway and the Thunderbird extension, starting at 1.0.0. Releases are tagged vX.Y.Z, and the extension's version matches the product's. Each GitHub Release carries that version's changelog section as its notes. The older thunderbird-vX.Y.Z tags remain as the extension's history.

- [Internal] [Filtering] `judge_comparisons` gets a row when the two judges agree too, with an empty field list, so the System view can show how often they disagree. (#75)

- [Internal] [Filtering] Laya's readiness metric `false_bounce_rate` is renamed `extra_bounce_rate`, since it counts bounces the primary did not make rather than mistakes. `/laya/status` also reports the false-bounce rate of each backend on human labels. `LAYA_READY_MAX_EXTRA_BOUNCE` sets the threshold, and the old variable name still works. (#75)

- [Internal] [Dashboard] The Worker checks the token Cloudflare Access attaches to every dashboard request: its signature against the team's published keys, the application's audience tag, the issuer and the expiry. A request that reaches the Worker without passing Access, or before `ACCESS_TEAM_DOMAIN` and `ACCESS_AUD` are set, gets 403. (#73)

- [Visible] [Dashboard] The dashboard is split into five views: Overview, Activity, Policy, Audit and System. The view and any Activity filter are kept in the address, so a link or a reload returns to the same place. It follows the system light or dark theme unless one is picked in the header, and it refreshes every minute while the tab is visible.

- [Visible] [Dashboard] Any message opens in a side panel showing its verdict, reasoning, recipient, injection check, saved content and the rule that decided it, with a button that removes that rule. Before, only hard bounces could be opened.

- [Visible] [Dashboard] Removing a policy entry asks first in a dialog that names the list. A search box above the policy filters every list at once. The sender lists are now called Always accept, Always defer and Always reject, with their SMTP codes beside them.

- [Visible] [Thunderbird] The extension signs in with its own secret, `MERCURY_EXTENSION_SECRET`, which the Worker accepts only for rule proposals, instead of the backend's `MERCURY_SHARED_SECRET`. Set the new secret on the Worker and paste it into the extension's options. Until then, the old shared secret keeps working there.

- [Internal] [Dashboard] Dashboard pages are no longer cached, can't be framed by another site, and carry a Content Security Policy. A POST whose Origin is not the dashboard's own gets a 403. The message list no longer sends the saved body and analysis of hard bounces, which only the message panel reads.

- [Visible] [Telegram] Only a 421 soft deferral sends an individual Telegram report. Hard bounces and accepted mail show up in the dashboard and the daily digest instead.

- [Visible] [Filtering] The Telegram brief now writes a proposed semantic rule as a full sentence describing what a matching message says or asks for, not a bare label. A label such as "Political fundraising" lost to no-match on campaign mail that never used the word political, while the sentence form matched it. Together with the pre-approval self-test, this closes #55. (#55)

- [Internal] [Filtering] With the structured judge authoritative, the language-model judge runs only for a 421 or 550 decision. Accepted mail never pages, so its reasoning is the line built from the structured answers, and it gets its SMTP response without waiting on the gateway. (#61)

- [Visible] [Filtering] When the language-model judge's own verdict or disposition disagrees with the enforced one, the report leads with the structured line and quotes the judge's sentence as a dissent. Before, a bounced message could carry a sentence arguing that it was ordinary mail. (#61)

- [Visible] [Dashboard] The browser dashboard no longer authenticates with a
  shared HTTP Basic Auth password. A Cloudflare Access application on
  mercury.rpgm.tools/dashboard* now gates entry by email identity instead,
  reusing the same reusable Access policy already used elsewhere. The daily
  digest email's own automated fetch of the same routes (backend/digest.py)
  switched from that shared password to a Cloudflare Access Service Token
  (CF-Access-Client-Id/CF-Access-Client-Secret headers), authorized through a
  Service Auth policy on the same application rather than a second human
  credential. The Worker no longer holds or checks a DASHBOARD_PASSWORD
  secret at all.

- [Visible] [Filtering] A domain sender-list or custom-action entry now
  also covers its own subdomains, at any depth - whitelisting paypal.com
  now also covers a sender at billing.paypal.com. When entries in
  different lists both cover a sender's domain, the longer, more specific
  entry wins, the same way an exact address already outranks any domain
  entry. Address selectors are unaffected; they only ever match themselves.

- [Visible] [Pipeline] The prompt-injection classifier reference server now
  runs `meta-llama/Llama-Prompt-Guard-2-86M` instead of
  `protectai/deberta-v3-base-prompt-injection-v2`. The previous model
  false-flagged ordinary transactional email (password resets, account
  notices) as `INJECTION`; the new one was benchmarked clean against the
  same failing samples plus a real-attack sample, with no false positives
  either direction. The HTTP contract (`{"label": "SAFE"|"INJECTION",
  "score": <float>}`) and `PROMPT_INJECTION_CLASSIFIER_URL` are unchanged,
  so this is a drop-in swap for any consumer.

- [Visible] [Pipeline] A message the judge accepts outright (disposition 250)
  no longer pages Telegram on the judge's own subjective alert level alone.
  Only a soft-defer (421), a hard-bounce (550), or a real prompt-injection
  finding can still trigger a STANDARD or URGENT ping; an accepted message
  now stays silent regardless of category or how confident the judge's
  wording sounded, covered by the daily summary and dashboard instead. Fixes
  a recurring false-alarm pattern where routine account-security
  notifications (e.g. a legitimate "new login" email) paged Telegram despite
  a LEGIT verdict and a SAFE injection screen.

### Removed

- [Visible] [Dashboard] The Hard bounces table and its API are gone. Rejected mail is one filter on Activity, listed in order with everything else. (#65)

### Fixed

- [Internal] [Digest] The digest reads its Access service-token values without the `CF-Access-Client-Id:` or `CF-Access-Client-Secret:` label that Cloudflare shows beside them. The stored values carried that label, so Access never accepted the token and the digest could not read the dashboard API. (#74)

- [Internal] [Pipeline] The agent gateway listens on 127.0.0.1 unless `AGENT_GATEWAY_HOST` is set, and the backend reaches it through host.docker.internal. It refuses a request body over 1 MB, and a command that exits non-zero or prints nothing gets 502. Before, an empty reply reached the judge parser and was accepted. (#71)

- [Visible] [Filtering] When the free-text judge names a verdict other than LEGIT but gives no disposition, the message is deferred with 421. It was accepted before. (#70)

- [Internal] [Telegram] The raw message an open Telegram brief keeps for a Deliver decision is encrypted in `pending_approvals.json`, dropped after seven days, and the file is written owner-only. An existing plaintext copy is encrypted the next time the file is written. (#72)

- [Visible] [Dashboard] The counts and charts for the last day, the last week and the last 30 days now cover exactly that span. Stored timestamps were compared as text against a different format, so every message from the whole cutoff date was counted, and the daily message card could show nearly twice the real number. Retention deletes were off by the same day.

- [Visible] [Dashboard] A panel whose data fails to load says so, instead of showing an empty table or "No open action items". Dashboard API errors now return HTTP 500, and a failed Complete on an action item shows why.

- [Visible] [Dashboard] Standing rules counts the rules in the live policy. It was rebuilt from the change log, where an add and its dashboard reversal were logged under different text, so the count only grew.

- [Visible] [Digest] The daily digest builds again. It read the paginated dashboard endpoints as plain lists and failed on every run once pagination landed. It now pages through each one until it covers the last 24 hours, and takes the standing rule count from the live policy. (#66)

- [Visible] [Pipeline] Accepted mail that Mercury cannot deliver is deferred instead of lost. With `MERCURY_DELIVER_ACCEPTED_MAIL` on, a failed IMAP APPEND, a repeat call while the first is still running, a pipeline error, and an unreachable backend now answer 421, so the mail host retries. All of these answered 250 before, which ended delivery with nothing in the mailbox. The retry repeats only the APPEND, and a message appended before a later step failed is not appended again. A payload with no raw message is still accepted, since a retry could not deliver it, and now sends a Telegram alert naming it. Set `CUSTODY_REQUIRED=true` on the Worker alongside the backend flag.

- [Visible] [Pipeline] The webhook URL now ends in a secret token, `MERCURY_WEBHOOK_TOKEN`, and a call without it gets a 421, so a mistyped URL defers mail rather than bouncing it. Set the token as a Worker secret and change the webhook URL at the mail host; `WEBHOOK_ALLOW_TOKENLESS=true` keeps the old path open during the switch.

- [Visible] [Telegram] A Gandalf handoff that names a hostname blocked by ForwardEmail's link filter is sent again with that hostname written as `host[.]tld`, instead of failing with "Could not reach Gandalf". A failed handoff now logs the SMTP reply. (#64)

- [Visible] [Telegram] Approve, Discard and decision buttons on a Telegram card now take effect. The Hermes gateway holds the bot's only getUpdates connection, and its relay plugin had never forwarded a tap. A relayed update from any other chat is ignored, and so is a relayed reply to a message Mercury did not send, so a reply meant for Loremaster cannot approve an open brief. (#63)

- [Internal] [Filtering] A language-model judge error or timeout no longer discards the structured verdict. The exception used to escape `asyncio.gather()` and fail the whole message open to 250 with a pipeline-error page, even when a confident bounce had already come back. (#61)

- [Visible] [Pipeline] An accepted message (disposition 250) was being
  reported back to the original sender as a hard bounce, ever since Mercury
  first went live - ForwardEmail's own webhook error-code translation only
  recognizes a thrown status in the 400-599 range as a real SMTP reply, so
  250 fell through to that logic's unconditional default of 550 and told
  senders their mail failed even though it was delivered correctly. Soft-defer
  (421) and hard-bounce (550) were never affected, since both already fall in
  that range and round-trip to the sender correctly. An accept is now signaled
  to ForwardEmail as a literal HTTP 200 instead of the raw disposition code.

- [Visible] [Thunderbird] [Pipeline] The unsubscribe agent submitted the
  wrong recipient email for an account with more than one identity: when no
  message header matched a known identity, the flagging popup fell back to
  the account's first identity rather than admitting it did not know which
  one was actually meant, and that guess was wrong for a message sent to a
  different identity on the same account. It now sends no address at all in
  that case, so the backend reports FAILED and asks rather than acting on a
  guess - a wrong address submitted to a real unsubscribe form is a wrong
  action taken silently, not a missing one (v0.3.19).

- [Visible] [Pipeline] The agent gateway's own subprocess timeout defaulted
  to 60 seconds, far shorter than a real browsing task (checking a route's
  domain, visiting it, filling a confirmation form) can need, and shorter
  than the backend's own 180-second client timeout - so a genuinely slow
  but legitimate agent call died with a 504 well before the backend would
  have given up waiting. Raised to 240 seconds on the gateway and 300 on
  the backend client, keeping the gateway's own timeout safely below the
  client's so a slow call still gets the gateway's informative 504 rather
  than the client's blunter connection-level timeout.

- [Visible] [Pipeline] An approved action's own failure (an agent-gateway
  timeout, a malformed judge response) used to propagate into
  `poll_forever`'s blanket per-update exception handler, which silently
  slept and moved on - no log line, no Telegram message. The recipient's
  last signal was a live "working on it" progress update that just stopped
  forever, with the brief stuck open on its stale original action.
  `_approve` now reports `Action failed: ...` back to Telegram and leaves
  the brief open on its original action so approving again retries the
  same thing; `poll_forever` now logs before sleeping so a future failure
  at least shows up in the container logs.

- [Visible] [Pipeline] A reply whose `reply_to_message` doesn't resolve to
  a tracked brief - too old to still be in the message index, or a reply to
  something a different Telegram participant said rather than Mercury
  itself - used to be dropped outright. It now falls back to whatever
  brief is genuinely still open, rather than the reply vanishing with no
  effect and no acknowledgement.

- [Visible] [Pipeline] [Thunderbird] The unsubscribe agent can now fill in
  the recipient's own subscribed email address when a confirmation page asks
  for one before it will process the request - common on Mailchimp and
  similar list-management providers. The flagging popup captures the
  account's own address (matched against the flagged message's
  Delivered-To/To/Cc headers, falling back to the account's default
  identity) and sends it alongside the flagged message; the browsing prompt
  is told it is safe to type into an email-confirmation field and is never a
  credential. Previously the agent had no such address at all and could only
  report `FAILED` (v0.3.18).

- [Visible] [Pipeline] The bounce-decision followup ("Also add this domain
  to the blacklist?") is now offered only when the outcome's own
  `recommendation` is `hard` (a route rejected as unsafe), rather than for
  every outcome that named a domain. A benign `FAILED` - such as an
  unsubscribe form that needed an email address that was not available - no
  longer prompts to blacklist what may be a perfectly legitimate sender.

- [Visible] [Pipeline] An approved unsubscribe no longer terminates as
  `SKIPPED_UNSAFE` for a sender whose `text/plain` alternative is a
  link-stripped rendering of the HTML. Such a part keeps the anchor text and
  drops every URL, so a footer reading `Unsubscribe | Update Profile` was the
  only trace of a route that really existed, and neither the `text/html`
  part carrying the `href` nor the `List-Unsubscribe` header ever reached the
  judge. Routes are now extracted from the headers and link targets before
  the prompt is built and stated in a labelled block ahead of the body, so
  the per-message size cap cannot remove them either. Quoted-printable soft
  line breaks are rejoined first, which repairs URLs previously recorded with
  a truncated host such as `manage.kmail-`. Extraction feeds only the action
  context: the dedup key, the injection classifier, and the judge's verdict
  still read the unmodified message.

- [Visible] [Pipeline] A message with no unsubscribe route at all now
  reports `FAILED` rather than `SKIPPED_UNSAFE`, which previously conflated
  finding nothing with rejecting something.

- [Internal] [Thunderbird] The flagging popup now sends the `text/html` part
  and the `List-Unsubscribe` and `List-Unsubscribe-Post` header values
  alongside the plain-text body, instead of discarding everything but the
  first `text/plain` part. Inline CSS, scripts, and comments are stripped
  first, and an over-budget document keeps its tail rather than its head,
  since an unsubscribe footer sits at the end (v0.3.17).

- [Internal] [Thunderbird] Removing the tabs permission (below) turned out
  not to be the whole story - the "module is not a constructor" crash
  stopped, but reply still triggered nothing. Checked Thunderbird's own
  current API documentation instead of continuing to guess: there is no
  dedicated "a compose window was opened" event in the compose API at all,
  and the pattern actually documented to work is windows.onCreated,
  checking the WINDOW's own type and then querying its tabs - not
  tabs.onCreated, which every previous attempt here used instead. Added
  windows.onCreated alongside the existing tabs.onCreated/onUpdated
  listeners (v0.3.16).

- [Visible] [Thunderbird] Found it: opening a reply threw "module is not a
  constructor" out of Thunderbird's own WebExtension API loader
  (ExtensionCommon.sys.mjs's asyncGetAPI), an uncaught exception in
  Thunderbird's own machinery that happened before any of this extension's
  code ever ran - which is why nothing was ever logged for reply, at any
  logging level. Removed the `tabs` permission added speculatively in
  v0.3.12: it was never actually required (tabs.onCreated/onUpdated/onRemoved
  fire without it; that permission only gates sensitive properties like
  url/title, not type), and its presence is what triggered the crash
  (v0.3.15).

- [Internal] [Thunderbird] v0.3.13's diagnostic logging used console.log,
  which Thunderbird's Browser Console filters behind its own "Logs" toggle
  (off by default) separately from "Warnings" and "Errors" - so a report of
  "nothing at all logged" was consistent with the code never running, but
  also with it running fine and simply being filtered out with no
  indication that was happening. Switched to console.warn, which isn't
  gated behind that toggle (v0.3.14).

- [Internal] [Thunderbird] Reply still triggers nothing at all - neither the
  prompt nor a logged error - even after the tabs.onUpdated and fail-safe
  changes below, and with no logging in place there was no way to tell
  whether either listener even fires for it. Added logging (temporary,
  meant to be trimmed once this is actually diagnosed) to every
  tabs.onCreated fire, every tabs.onUpdated fire that touches a tab's type,
  and every compose-details read, so the next attempt's console output
  shows what's actually happening instead of another guess (v0.3.13).

- [Visible] [Thunderbird] Replying still never triggered the sending-address
  prompt or an auto-matched From even after v0.3.11's tabs.onUpdated fix.
  Reading a reply's compose details could keep failing for longer than the
  short poll window allowed for, and that failure silently gave up instead
  of falling back to the prompt - the one outcome that must never happen,
  since it's what leaves the bare address in place. The poll window is
  longer now, and failing to read compose details at all (or failing to
  resolve a recognized type) now still opens the prompt rather than doing
  nothing. Also added the `tabs` permission, to remove any doubt about
  whether a tab's `type` was visible to the extension without it (v0.3.12).

- [Visible] [Thunderbird] Replying still never triggered the sending-address
  prompt or an auto-matched From, even after v0.3.10 fixed it for new
  messages and forwards. Replying from an already-open message tab converts
  that same tab into the compose editor in place instead of creating a new
  one, so tabs.onCreated - which only fires for a genuinely new tab - never
  saw it. tabs.onUpdated, watching for a tab's type changing to
  "messageCompose", now catches this case too, alongside onCreated for the
  new-tab case (v0.3.11).

- [Visible] [Thunderbird] The sending-address prompt introduced in v0.3.9 had
  four problems: it never appeared at all when replying or forwarding, since
  the compose.onComposeStateChanged event it relied on only fires on a later
  edit and never fired for a composer that was already fully populated the
  moment its tab existed; the popup window was too short for its own
  content; submitting it failed with "Could not establish connection" because
  it round-tripped the chosen address through background.js's runtime
  messaging instead of setting it directly; and it could not be dismissed
  with Escape. The trigger is now tabs.onCreated (fires once, reliably, for
  every new compose tab of any type), the popup sets the From address itself,
  the window is taller, and Escape closes it (v0.3.10).

- [Visible] [Pipeline] A repeated /ingest call for the same message - a
  retried webhook after a slow response, or two independent deliveries of
  it - was reprocessed from scratch every time: on an accepted message this
  appended a second copy into the mailbox via IMAP, and since the semantic
  judge is a live model call, a repeat was not guaranteed to reach the same
  verdict as the first call, so an already-delivered message could come
  back recorded as bounced. /ingest now keys a persisted dedup store off
  the message's own Message-Id (falling back to a content hash when one
  isn't present) and replays the first call's outcome for any repeat within
  a bounded retention window instead of re-running the classifier, judge,
  or delivery steps.

- [Visible] [Filtering] An open-ended brief instruction whitelisting or
  blacklisting several domains in one turn ("whitelist paypal.com and
  gog.com") only ever produced one sender-list entry - the SENDER_LIST
  response format had room for a single selector, so the judge silently
  dropped the rest rather than proposing all of them. It now accepts a
  comma-separated list of selectors under one disposition and turns each
  into its own separate policy entry.

- [Visible] [Telegram] A verdict report's fourth decision button always
  read "Deliver + whitelist" even when the message had already been
  delivered (250), where a tap could only ever do the whitelist half. It
  now reads "Whitelist" in that case, and a new fifth "Do nothing" button
  resolves a report that turned out not to need any standing change or
  action.

- [Visible] [Thunderbird] Right-clicking a message-list selection with
  nothing open in the reading pane and choosing "Flag for Mercury" did not
  open a usable request - the popup was looking at the displayed message,
  not the actual right-clicked selection, so it found nothing when the two
  differed. The context-menu click now hands its selection to the popup
  directly (v0.3.8).

- Initial scaffold: Cloudflare Worker gate, FastAPI backend, prompt-injection
  screening via a local classifier, redaction of the mailbox owner's own
  addresses, semantic verdict via model call, Telegram shadow reports.
- Shadow mode only - no message is ever blocked or bounced yet.
- Alert on pipeline failure instead of failing silently.
- Semantic verdict now goes through a configurable agent gateway instead of
  a bare model call, and includes a recommended disposition (250/421/550)
  alongside the verdict - not yet enforced.
- First rules-ledger entry: lewd/dating-site content recommends a hard
  bounce.
- Live mail now flows through the pipeline in shadow mode, not just a test
  alias.
- Refactored the backend around three explicit provider seams
  (`backend/providers/`: classifier, judge, notifier), each a small
  interface with one built-in implementation, so any of the three can be
  swapped independently. Renamed the environment variables accordingly and
  removed every hardcoded hostname/IP default.
- Genericized the agent gateway (`gateway/agent_gateway.py`, was
  `loremaster-gateway.py`): it now shells out to whatever command
  `AGENT_CHAT_COMMAND` names, instead of a hardcoded CLI path.
- Fixed the Worker gate always forwarding to a hardcoded `/ingest` path and
  discarding the backend's real response - it now forwards each request's
  own path and, outside the mail-webhook path, proxies synchronously and
  returns the backend's actual response.
- Added `/rules/propose` and a Thunderbird extension (`thunderbird/`): flag
  the open message, describe in plain language how it and similar messages
  should be handled, and the instruction is interpreted into a rules-ledger
  entry via the judge provider and appended immediately (reported via the
  notifier, not yet gated behind a confirmation step).
- `worker/wrangler.toml` is now gitignored (a `.example` template is
  committed instead) so a real deployment's hostnames are never committed.
- Fixed the Thunderbird popup silently doing nothing on click: it looked up
  the active message via `tabs.query({currentWindow: true})`, which does not
  reliably resolve to the 3-pane window's displayed message from inside a
  message-display-action popup, so the lookup failed before the button's
  click handler was ever attached. It now asks
  `messageDisplay.getDisplayedMessage()` for the active tab directly, and
  `init()` reports a visible error instead of failing silently if it can't
  read the open message.
- Redesigned the Thunderbird extension's popup and options page with a
  Mercury-themed look (a winged caduceus mark, a silver/sky-blue/gold
  palette) instead of unstyled default form controls.
- `/rules/propose` no longer commits a rule immediately. It now proposes a
  rule (and, if the instruction also calls for an action on mail that
  already exists, a separately scoped action) over Telegram and waits for a
  reply: "yes" commits the rule and carries out any action via the judge
  provider's own mailbox-action skill, "no" discards it, anything else is
  treated as feedback and the proposal is revised and re-sent (capped at a
  few rounds). New `backend/approvals.py` (persisted pending proposals) and
  `backend/telegram_approvals.py` (the reply loop itself, independent of
  whichever Notifier is configured).
- Fixed "NetworkError when attempting to fetch resource" on send: the
  popup's cross-origin POST to the configured Mercury URL was being
  blocked by CORS, since Firefox/Thunderbird extension pages need an
  explicit host permission to bypass it. Added `host_permissions:
  ["*://*/*"]` - can't be scoped narrower since the Mercury URL is
  user-configured rather than fixed at build time.
- Fixed the popup always reporting "No message is currently displayed"
  even with a message open. Two mistakes at once, both confirmed against
  Thunderbird's own official messageDisplay example: `getDisplayedMessages`
  needs an explicit tab id (querying with no tabId does not reliably find
  the displayed message from inside this popup, contrary to my previous
  fix's assumption), and it resolves to a `MessageList` object
  (`{messages: [...], ...}`), not a bare array - the code was checking
  `.length` on the wrapper object, which is always `undefined`.
- The Thunderbird extension now has a real release process: a
  `thunderbird-vX.Y.Z` tag triggers `.github/workflows/release-thunderbird.yml`,
  which builds the `.xpi`, attaches it to a GitHub Release, and points
  `thunderbird/updates.json` at it. The extension's `manifest.json` now
  declares `browser_specific_settings.gecko.update_url` pointing at that
  file, so an installed (non-temporary) copy checks for and applies new
  versions on its own - no more manual reinstall per release, as long as
  unsigned installs are still allowed for the profile. Bumped to 0.2.0.
- Flagging now supports selecting multiple messages at once (Thunderbird's
  `getDisplayedMessages` already returned an array - the popup only used
  to send the first one). All selected messages go into the same
  proposal, labeled `Message N of M`, capped at 10 messages / 2000 chars
  each. `/rules/propose`'s payload shape changed from a single `message`
  object to a `messages` array; no backward-compat kept since both ends
  ship together.
- Fixed the popup failing with "getDisplayedMessage is not a function":
  the real Thunderbird API is `messageDisplay.getDisplayedMessages`
  (plural, returns an array) - there is no singular `getDisplayedMessage`.
  My earlier fix for the dead submit button had guessed the wrong method
  name.
- `gateway/README.md` now documents running the gateway under a real
  process supervisor (systemd/launchd/pm2/etc.) instead of a bare
  `nohup ... &`, and fetching `AGENT_GATEWAY_SECRET` at process start
  rather than embedding it in a supervisor unit file. The reference
  deployment now does this via a `launchd` job on macOS.
- Documented that a VM-based Docker runtime (Colima, Lima, etc.) needs its
  own periodic health check independent of the container's own restart
  policy, since `restart: unless-stopped` doesn't help if the VM
  underneath it wedges. The reference deployment now runs a watchdog that
  checks Docker responsiveness every 5 minutes and escalates through
  restart strategies if not, also verifying the Mercury container itself
  comes back up.
- Added a `message_list` right-click context menu entry ("Flag for
  Mercury") to the Thunderbird extension, alongside the existing toolbar
  button - it opens the same popup via `messageDisplayAction.openPopup()`,
  so flagging no longer requires opening the message first.
- A thumbs-up reaction on a proposal message in Telegram now approves it,
  same as replying "yes".
- Added an unsubscribe action, alongside the existing mailbox action, for
  instructions that ask to be unsubscribed from a sender. Its safety is
  evaluated first (a link with no clear relationship to the sender's own
  domain, or a page asking for credentials, is treated as unsafe and never
  visited); if safe, tracking query parameters are stripped and the
  unsubscribe is completed, then the sending domain is set to soft-bounce;
  if unsafe, unsubscribing is skipped and the domain is set to hard-bounce
  instead. See "Executing an approved unsubscribe" in
  `docs/ARCHITECTURE.md`.
- **Enforcement is now live.** The backend's `/ingest` response status is
  the judge's actual disposition (250/421/550) rather than always 200, and
  the Worker gate now waits for it and returns it to the mail host - but
  fails open (accept) on anything short of a clean, recognized disposition
  from the backend (unreachable, slow past a fixed timeout, or an
  unrecognized status), so infrastructure trouble can never itself cause a
  bounce. `MERCURY_SHADOW_MODE=true` reverts to report-only without a code
  change or redeploy.
- Fixed the "Flag for Mercury" context-menu entry never appearing: it was
  only registered inside `runtime.onInstalled`, which Thunderbird's own
  official `quickfilter` example warns against for exactly this reason -
  `menus.create()` now runs unconditionally at background-script top level
  (guarded against the resulting "already exists" rejection on a normal
  restart), matching the pattern Thunderbird's own examples use.
- Replaced thumbs-up-reaction approval with inline keyboard buttons
  (Approve/Discard) on each proposal message. Telegram's Bot API only
  delivers `message_reaction` updates when the bot is an administrator in
  the chat - a role that cannot exist in a private one-on-one chat, so a
  reaction there was silently never received. Plain "yes"/"no" text replies
  still work as before; anything else is still read as revision feedback.
- Unsubscribe no longer adds a bounce rule automatically. It reports its own
  outcome back to Telegram first (`UNSUBSCRIBED` / `FAILED` /
  `SKIPPED_UNSAFE`, plus a summary), then separately asks - as its own
  inline-button question - whether to add the sending domain to the
  blacklist (hard bounce), the greylist (soft bounce), or leave it alone. An
  unsubscribe request is not itself a request for a standing rule.
- The verdict step now also assigns a category (from a fixed label set:
  newsletter, promotional, transactional, account security, personal,
  social, financial, phishing, scam, malware, other) and its own alert
  level (none / standard / urgent) - a judgment call on whether the
  recipient should be pinged in Telegram right now versus having it show up
  in the daily summary and dashboard instead. Only standard and urgent
  alerts reach Telegram individually now; routine traffic, including most
  hard bounces, no longer pings on every message.
- Added a structured event log backing a forthcoming dashboard and daily
  summary: every verdict, rule change, and mailbox/unsubscribe action is
  now recorded to a Cloudflare D1 database (`worker/schema.sql`), written
  through a new authenticated `/log` route on the Worker gate rather than
  giving the backend its own Cloudflare credentials
  (`backend/event_log.py`). A hard-bounce recommendation also saves the
  full message and reasoning, so it can be reviewed later without having
  had to catch it live. Logging is fire-and-forget and never affects
  delivery if it fails.
- Approving an action (mailbox or unsubscribe) now sends an immediate
  "working on it" message before the agent call, which can take a while -
  the button-tap toast alone was too easy to miss, leaving it unclear
  whether a tap or reply had actually registered. The agent is also now
  asked to post its own brief progress updates as it works (e.g. "Examining
  the unsubscribe link...") rather than going quiet until the final report.
- Removed the parenthetical disposition explanation from the
  Blacklist/Greylist/No bounce button labels themselves (it stays in the
  question text above them).
- The rule-proposal interpreter can now be told an instruction arrived via
  speech-to-text dictation (a `via_dictation` flag, plumbed through from
  `/rules/propose` but not yet set by any real input method) - it's asked to
  read past likely transcription errors and infer intent rather than take
  garbled phrasing literally, still deferring to the normal revise-feedback
  loop when genuinely unclear.
- Gave the extension a real icon (a winged-helmet shield mark) instead of
  Thunderbird's default puzzle-piece placeholder - used in `icons/`, the
  toolbar button, and the context-menu entry. The source image had a
  checkerboard baked into its pixels as fake transparency rather than a real
  alpha channel; rebuilt with a genuine one by flood-filling only the
  background region connected to the image border (so similarly-toned
  pixels inside the artwork itself are left alone), then cropped and padded
  to a square at the sizes Thunderbird actually uses (16/32/48/64/96/128).
- Added the categorized taxonomy's two missing common cases -
  shipping/delivery notices and political/fundraising asks - as their own
  labels rather than folding into transactional/promotional.
- Added a first dashboard at `/dashboard` on the Worker's own domain: 24h/7d
  summary cards, a category breakdown, a filterable (accepted/deferred/
  bounced) recent-activity table with color-coded rows, and recent rule
  changes and actions - all reading live from the D1 event log
  (`worker/src/dashboard.js`, new `/dashboard/api/*` routes in
  `worker/src/index.js`). Gated by HTTP Basic Auth against a
  `DASHBOARD_PASSWORD` Worker secret - the browser prompts once and
  remembers it; Cloudflare Access (restricting by the actual owner email)
  is a stronger option to layer on later if wanted, but needs Zero Trust
  account configuration this Worker can't set up on its own.
- Added trend charts (message volume by disposition, category volume) over
  the last 30 days to the dashboard, rendered as inline SVG built from D1
  query results on the Worker itself - no client-side charting library or
  canvas (`renderStackedBarSVG` in `worker/src/dashboard.js`).
- Added a hard-bounce detail view: an aggregate list of every hard-bounced
  message, expandable per row to the full saved message text and the
  judge's full reasoning, plus - when a specific standing rule decided the
  disposition - that rule's text and a control to reverse it. The judge now
  reports which rule (if any) applied, verbatim, alongside its verdict
  (`RULE_MATCH` in `backend/app.py`'s prompt), stored in a new
  `messages.triggered_rule` column. Reversal calls a new backend endpoint,
  `POST /rules/reverse`, authenticated the same way the backend's own calls
  into the Worker's `/log` route are (`X-Mercury-Secret` against the shared
  secret both sides hold) - the rules ledger lives only on the backend's
  filesystem, not in D1, so the Worker cannot remove a rule from it
  directly.
- Added an action-item checklist to the dashboard: open `action_items` rows
  with a checkbox that marks one complete
  (`POST /dashboard/api/action-items/{id}/complete`, setting the existing
  `completed_at` column rather than adding a redundant boolean one).
- Both the rule reversal and action-item completion are recorded to the
  `admin_log` table.
- Fixed the dashboard loading over plain HTTP with a "Not Secure" warning:
  the Worker now redirects any `http://` request to `https://` itself
  (301) rather than relying on a zone-level setting, and dashboard
  responses send `Strict-Transport-Security` so the browser remembers to
  use HTTPS for this domain going forward.
- Fixed real mail never reaching the pipeline at all: the ForwardEmail
  catch-all and test aliases were configured against `/webhook` and
  `/webhook-test`, but the Worker and backend only ever implemented
  `/ingest` - every real incoming message had been 404ing since the alias
  was created. Confirmed by checking the backend's own request log rather
  than assuming the configured URL matched the code. Fixed by treating
  `/webhook` and `/webhook-test` identically to `/ingest`.
- Discovered (via the ForwardEmail API, checking the actual alias
  configuration rather than assuming) that the catch-all alias - and five
  other aliases - deliver directly to `aaron@rpgm.tools`'s real mailbox in
  parallel with, or instead of, the Mercury webhook. Since ForwardEmail
  delivers to multiple recipients on one alias independently with no
  cross-talk, this meant Mercury's disposition had never actually been
  able to block anything from reaching the inbox.
- Added the other half of enforcement: an accepted (250) message is now
  delivered into the real mailbox by Mercury itself via IMAP APPEND
  (`backend/mail_delivery.py`), tagged with `X-Mercury-Verdict`,
  `X-Mercury-Category`, and `X-Mercury-Disposition` headers, using the
  original raw message ForwardEmail's webhook payload includes rather than
  a reconstruction. Soft-deferred and hard-bounced messages are simply
  never appended - that's what makes enforcement actually binding, instead
  of advisory alongside an independent parallel delivery. Gated by
  `MERCURY_DELIVER_ACCEPTED_MAIL` (default off) since flipping it on must
  happen together with removing the mailbox's own address from each
  affected alias's recipient list, never one without the other.
- Validated the IMAP delivery path end to end (a test message landed in
  the real mailbox tagged with the right headers), then cut over all six
  affected ForwardEmail aliases (the catch-all, `dallenb4`, the
  `aaron*/strider*/aragorn*/neostryder*` regex alias, `verification`,
  `/^dallen(.*)$/`, and `/^finance(.*)$/`) to route through Mercury instead
  of delivering to `aaron@rpgm.tools` directly, preserving any other
  co-recipient on the same alias (e.g. `dallenb4@rpgm.tools` stays on the
  `/^dallen(.*)$/` alias, unfiltered, exactly as before). Enforcement is
  now actually binding for the first time - every path that reaches the
  real inbox goes through Mercury's classifier and rules ledger first.
- Fixed the backend Dockerfile's explicit per-file COPY list (the same
  pattern that caused a real outage earlier this session) by copying every
  `.py` file in the directory instead, so a future new module can't be
  left out of the image by omission again.
- The Thunderbird extension now applies a color-coded native tag to every
  new message, one per judge category, based on its `X-Mercury-Category`
  header. `messenger.messages.tags.create()` runs once per category at
  background-script startup, checked against `tags.list()` first so it
  stays idempotent across restarts; `onNewMailReceived` then reads each new
  message's full headers, matches the category to its tag, and applies it
  via `messenger.messages.update()`, merging with any tags already on the
  message rather than replacing them. Added the `accountsRead`,
  `messagesUpdate`, `messagesTags`, and `messagesTagsList` permissions this
  requires. Bumped to 0.3.3.
- Added a daily digest email (`backend/digest.py`): once a day at 7am
  America/Phoenix time (a fixed UTC-7 offset - Arizona does not observe
  DST), the backend gathers the last 24 hours of activity from the Worker's
  existing `/dashboard/api/*` routes over authenticated HTTPS, and sends a
  standalone HTML email (inline CSS only) to `aaron@rpgm.tools` covering
  message volume, verdict and category breakdowns, a ledger of rule
  changes/actions/hard bounces, the current standard/urgent alert list, and
  a short insights paragraph from the judge provider. Sent from
  `gandalf@rpgm.tools` via ForwardEmail's SMTP. Runs as a plain `asyncio`
  background task inside the existing FastAPI service - no new dependency
  and no separate cron container. Gated by `MERCURY_DASHBOARD_USER`/
  `MERCURY_DASHBOARD_PASSWORD` (the same Basic Auth the browser dashboard
  already uses) and `MERCURY_DIGEST_SMTP_USER`/`MERCURY_DIGEST_SMTP_PASSWORD`;
  any missing, and it logs a skip reason at startup instead of running.
- Fixed the context menu entry and icon vanishing after the category-chip
  update: `ensureCategoryTagsExist()` ran unguarded at background-script
  top level, after the context menu and its click listener were already
  registered - an uncaught rejection there could take the whole background
  page down with it. Wrapped it and the per-message tagging call in their
  own try/catch, logging instead of throwing, so a tagging failure can't
  affect the menu, popup, or icon. Bumped to 0.3.4.
- Fixed the release workflow's `.xpi` never containing `background.js` or
  `icons/` - only `manifest.json`, the popup, and the options page were
  ever zipped, even though the manifest declares both as required
  resources. Every installed release built by this pipeline has been
  missing its own background script and icons since the workflow was
  created; a temporary/unpacked load reads the whole folder directly and
  was never affected, which is why this went unnoticed.
- Fixed a silent failure in the Telegram approval loop's final report:
  `_send()` swallowed every exception with no logging, and never truncated
  its outgoing text - a mailbox action's own report of what it did (e.g.
  every message it deleted) can easily exceed Telegram's ~4096 character
  limit, and Telegram rejects an oversized message outright. Now the text
  is truncated before sending, a send failure is logged to `admin_log`
  instead of disappearing, and a short fallback notice ("check the
  dashboard's Recent Actions") is sent so the recipient is never left in
  total silence about whether an approved action actually ran.
- Fixed the dashboard's trend charts bucketing messages by UTC calendar
  date instead of Phoenix time: a message received in the evening (Phoenix
  is a fixed UTC-7 offset) already falls on the next UTC day, so it showed
  up under tomorrow's date. Both the D1 query's `date(received_at)` and the
  chart's day-axis generation now shift by the same fixed 7 hours before
  taking the calendar date.
- Fixed flagged-message requests always getting framed as a rule proposal,
  even a purely one-time mailbox action with no standing preference
  intended. `interpret_instruction()`'s prompt treated rule extraction as
  the primary task and action detection as an afterthought; it now asks
  whether the instruction expresses a standing preference and/or an action
  on existing mail as two independent, equally optional questions. The
  Telegram proposal message now reads "rule proposed", "action proposed",
  or "rule + action proposed" depending on what's actually there, instead
  of always showing a rule line (previously "Rule: None" when there wasn't
  one).
- Added a caveat check to rule proposals: `interpret_instruction()` and
  `revise_instruction()` now also judge whether a proposed rule actually
  adds distinguishing criteria beyond the baseline verdict step's own
  SPAM/PHISH/LEGIT/UNSURE reasoning, or whether it just restates "obviously
  bad mail should be blocked" and would therefore never be the deciding
  factor. The rules ledger is semantic by design - a broad rule is meant to
  be supported - but the recipient now sees a direct heads-up before
  approving one that's unlikely to ever do anything, instead of finding out
  after the fact.
- Replaced the single-shot rule/action parse with an open-ended brief.
  `interpret_instruction()`/`revise_instruction()` are gone; `advance_brief()`
  decides among QUESTION/RULE/ACTION/CAVEAT each turn against the brief's
  full history, so an unclear request gets asked about over Telegram
  instead of forced into a rule. Every message Mercury sends for a brief -
  not just its first proposal - is tracked back to it, so any reply
  continues the same conversation rather than being silently dropped; a
  resolved brief stays reachable too, and a later challenge to its outcome
  gets a real answer from `discuss_resolved_brief()` rather than nothing.
  `backend/approvals.py`'s store now holds full turn history and a
  message-id-to-brief index rather than one flat proposal dict.
- Fixed per-message verdict reports (the "Mercury report" / URGENT alerts
  sent for a STANDARD or URGENT verdict) being unreplyable - they went out
  through the one-way `Notifier` interface, which never captured a message
  id, so a reply asking "why was this UNSURE" or "whitelist this sender"
  had nothing to route back to. They now go out through
  `send_trackable_report()`, opening a brief the same way a proposal does,
  so they're a normal part of the same conversation. Pipeline-failure
  alerts are unaffected - those aren't about a specific email and stay on
  the plain one-way `Notifier` path.
- [Visible] Fixed the Thunderbird flag popup showing a literal "Proposed:
  null" when a flagging instruction produced only an action (for example an
  unsubscribe-plus-hard-bounce request) with no standing rule attached. The
  status line now omits the rule line entirely when there is none, and
  reads "Proposed: <action>" instead of "Also proposed: <action>" in that
  case.
- [Visible] Fixed the daily digest email showing raw ISO timestamps (with
  microseconds and a UTC offset) in the "Needs a look" and ledger tables,
  and let a single verbose piece of judge reasoning stretch a table row
  across many lines. Timestamps now render as short Phoenix-local times,
  and the reasoning, subject, and sender columns are length-capped; full
  detail is still available on the dashboard.
- [Visible] Fixed a brief proposing an action that could never actually
  happen: asked to "un-defer" mail that had been given a 421 disposition,
  Mercury proposed a `MAILBOX` action against a "Deferred mail" folder that
  doesn't exist, because a 421 or 550 disposition rejects the message at
  SMTP time and it was never delivered anywhere - there is no folder to act
  on. `advance_brief()` (`backend/app.py`) is now grounded with the
  mailbox's real IMAP folder list (`mail_delivery.list_folders()`) and with
  the fact that a 421/550 disposition means the message was never stored,
  so it never invents a folder and knows to explain via `CAVEAT` instead of
  proposing an action that can't do anything. `CAVEAT` itself is broadened
  to cover this case (not just a rule that doesn't add anything), and a
  caveat with no rule or action attached now reaches Telegram as its own
  message instead of being silently replaced with "nothing to add or do."
  Also strengthened the brief prompt to decompose a multi-part request into
  whatever combination of a rule and an action actually satisfies it,
  rather than transcribing it close to verbatim.
- [Internal] Replaced the flat semantic rules ledger with one versioned,
  atomically written filtering policy containing deterministic blacklist,
  greylist, and whitelist sender entries; 550, 421, and 250 semantic rule
  buckets; and standing custom actions. Exact sender addresses override
  domains, and adding a selector to one deterministic list removes it from
  the other two. Legacy policy migrates in place with the known sender and
  semantic entries, omitting the superseded PayPal/GOG exception and Nellis
  Auction test.
- [Visible] Deterministic sender matches now provide the final disposition
  before content processing and skip both the injection classifier and
  semantic judge. Their message events contain an explicit skipped-list
  injection label, verdict, category, and list-match reasoning. Whitelist
  matches also skip content scanning by design. Accepted deterministic
  matches use a `SENDER_LIST` Thunderbird category tag.
- [Visible] Split the semantic judge context into labeled 550, 421, and 250
  rule blocks, retaining exact `RULE_MATCH` reversal. Recalibrated the
  general prompt toward LEGIT/250 for ordinary transactional mail and
  identifiable business newsletters, reserving 421 for concrete ambiguity
  and 550 for clearly malicious, lewd, or unsolicited spam content.
- [Visible] Added Unsubscribe, Soft-bounce, Hard-bounce, and Deliver +
  whitelist buttons to STANDARD and URGENT Telegram reports. The one-message
  action executes first; any matching sender-list entry is presented
  afterward as a separate Approve/Discard proposal. A retained raw message
  supports manual delivery after defer and is removed from approval state
  when the decision runs or the brief resolves.
- [Visible] Added standing custom actions. Native folder routing changes the
  IMAP APPEND target for accepted mail; non-native instructions run through
  the scoped mailbox-action agent after successful delivery. The migrated
  list starts empty.
- [Visible] Added authenticated dashboard management for all deterministic
  sender lists, semantic rule buckets, and standing custom actions,
  including visible warnings for any unrecognized text encountered during
  legacy migration.
- [Visible] Deterministic blacklist, greylist, and whitelist matches now
  require ForwardEmail's own `dmarc` webhook verdict to report a pass for
  the claimed `From:` domain. A missing, failed, or malformed verdict sends
  the message through the normal classifier and semantic judge instead, and
  the message event records why the unauthenticated match was skipped. A
  domain with no published DMARC policy never takes the deterministic path
  in either direction - this was deliberately changed from an initial
  approach that re-parsed the raw message's own `Authentication-Results`
  headers, since those can carry a forged assertion claiming to be from a
  server other than ForwardEmail itself (ForwardEmail only strips forgeries
  of its own identity), which would have reopened the exact spoofing gap
  this check exists to close.
- [Visible] Fixed a resolved brief being a dead end: any reply after a
  brief settled - even one asking whether an earlier request actually got
  carried out - used to get a purely conversational answer that could never
  itself change anything, no matter how explicit the recipient's follow-up
  was. A brief no longer distinguishes "still open" from "already resolved"
  for the purpose of what a reply can do - every reply is re-read against
  the full conversation, and a corrected understanding now proposes the
  actual change or action right then rather than requiring the message be
  re-flagged from scratch. A new `REPLY` field lets a turn answer a direct
  question (e.g. "no, that was never done") without having to invent a
  filtering change or action just to say something. Also removed the fixed
  round limit that used to auto-discard a brief that had gone back and
  forth for a while - an unresolved brief now stays reachable for as long
  as it takes, rather than getting silently abandoned mid-conversation.
- [Internal] Fixed `_parse_brief_response`'s field regexes matching a field
  name anywhere in the text rather than only at the start of a line, which
  meant `ACTION:` could match inside `CUSTOM_ACTION:` and silently return
  the wrong value (or the custom action's own text) whenever both fields
  were present in the same response. Field patterns are now anchored to an
  actual line start.
- [Visible] Approved unsubscribes can now pause with `NEEDS_SIGNIN` when a
  verified sender-related preferences page requires an account login.
  Mercury posts a 10-minute, single-use form link into the same Telegram
  brief so the credential is entered on Mercury's own TLS-protected domain,
  never in bot chat. Unanswered prompts end without a bounce suggestion, and
  any MFA or 2FA challenge stops with a clear manual-completion result.
- [Internal] Added a memory-only, single-use credential prompt store, public
  token-authorized backend GET/POST endpoints with 4 KB request limits, and
  matching Cloudflare Worker form routes with HSTS and no-store headers.
  The unsubscribe executor supplies the submitted value to one scoped judge
  retry, immediately removes it from pending memory, and prevents it from
  reaching event logs or persisted brief history.
- [Visible] The dashboard's messages, hard-bounces, rule-change, and actions
  tables now have pagination: a 20/50/100 page-size selector plus Prev/Next,
  instead of a single fixed-size page with no way to see older rows.
- [Visible] The event log now purges automatically. A daily Worker cron
  deletes messages, actions, rule-change, and admin-log rows older than a
  configurable window (`LOG_RETENTION_DAYS`, defaulting to 365 days), and
  completed action items past the same window. An open action item is never
  purged by age alone.
- [Visible] Added a `GANDALF` brief action for handing a flagged message to
  Gandalf/Loremaster for separate competitor, canon, research, or planning
  work. Once approved, Mercury emails the summarized instruction and flagged
  context to `gandalf@rpgm.tools` and reports whether the handoff was sent.
- [Internal] Added `backend/gandalf_relay.py`, an SMTP-over-SSL relay that
  reuses the mailbox's existing IMAP username and password. Its SMTP endpoint
  is configured by `MERCURY_MAILBOX_SMTP_HOST` (default
  `smtp.forwardemail.net`) and `MERCURY_MAILBOX_SMTP_PORT` (default `465`).
