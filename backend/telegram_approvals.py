"""An open-ended, multi-turn brief over Telegram between the recipient and
Loremaster about a flagged message - not a rigid one-shot form.

This is deliberately not folded into providers/notifier.py: that provider is
a one-way "send an alert" contract, while this needs an actual back-and-forth
conversation - a different enough shape that forcing it through the same
interface would only obscure both. It talks to Telegram directly and
independently of which Notifier is configured, because a conversation needs a
channel that can receive messages, not just send them.

Flow: propose_new() opens a brief with the flagged message and the
recipient's instruction, and asks Loremaster to advance it - the result is
either a QUESTION (sent as plain text, brief stays open awaiting an answer),
typed filtering changes and/or an ACTION (sent with Approve/Discard buttons),
or a plain REPLY when nothing needs to change but something needs saying.
poll_forever() long-polls for button taps and replies. Every message Mercury
sends for a brief is tracked back to it - not just the first one - so a
reply to ANY message in that thread (a question, a proposal, an "approved,
working on it", the final outcome) continues the same conversation rather
than going unanswered. Approval or discard resolves the brief (it is never
deleted, and "resolved" is not a dead end), so a later reply - even one
that arrives long after the brief settled - is re-read with Loremaster's
own judgment over the full history: it can answer a question about what
happened, and it can just as well propose a correction or a brand-new
change or action if that's what the reply actually calls for. Nothing
resolves this into silence; the only way a brief stops being reachable is
the recipient being satisfied with where it landed.

Reactions (thumbs-up) were tried first but Telegram's Bot API only delivers
message_reaction updates when the bot is an administrator in the chat - a
role that cannot exist in a private 1:1 chat, so it never fires there.
Inline keyboard buttons are the private-chat-compatible equivalent for the
approve/discard step; free-text reply is how the conversation itself works.
"""
import asyncio
import json
import logging
import os
from datetime import datetime, timezone

import httpx

import cresset_mirror
import event_log
from approvals import ApprovalStore

API_BASE = "https://api.telegram.org/bot{token}"
TELEGRAM_TEXT_LIMIT = 4000

logger = logging.getLogger(__name__)


class TelegramApprovals:
    def __init__(
        self, store: ApprovalStore, advance, finalize, execute_action,
        execute_message_decision,
    ):
        self._store = store
        self._advance = advance
        self._finalize = finalize
        self._execute_action = execute_action
        self._execute_message_decision = execute_message_decision
        self._bot_token = os.environ["TELEGRAM_BOT_TOKEN"]
        self._chat_id = os.environ["TELEGRAM_CHAT_ID"]
        self._api = API_BASE.format(token=self._bot_token)
        self._offset = 0

    async def send_trackable_report(
        self, text: str, message_context: str, message_metadata: dict
    ) -> None:
        """A per-message verdict report (unlike a pipeline-failure alert) is
        about a specific email the recipient might reasonably want to react
        to - "whitelist this sender", "why was this UNSURE" - so it opens a
        brief the same way a proposal does, rather than firing through the
        one-way Notifier with no way to ever pick up a reply to it."""
        brief_id = self._store.create_brief(
            message_context, message_metadata=message_metadata
        )
        self._store.append_turn(brief_id, "loremaster", text)
        # "Deliver" is only a real action when the message was not already
        # accepted - once it landed (enforced 250), that button would just
        # re-propose the whitelist half of what "deliver" normally offers,
        # so it's relabeled to say so rather than implying redelivery.
        already_delivered = bool(message_metadata.get("already_delivered"))
        mode = await cresset_mirror.delivery_mode()
        if mode == "cresset" and await cresset_mirror.ask_report(brief_id, text, already_delivered, mode=mode):
            return

        deliver_label = "Whitelist" if already_delivered else "Deliver + whitelist"
        keyboard = {
            "inline_keyboard": [
                [
                    {"text": "Unsubscribe", "callback_data": f"decision:unsubscribe:{brief_id}"},
                    {"text": "Soft-bounce", "callback_data": f"decision:soft:{brief_id}"},
                ],
                [
                    {"text": "Hard-bounce", "callback_data": f"decision:hard:{brief_id}"},
                    {"text": deliver_label, "callback_data": f"decision:deliver:{brief_id}"},
                ],
                [
                    {"text": "Do nothing", "callback_data": f"decision:dismiss:{brief_id}"},
                ],
            ]
        }
        message_id = await self._send(text, keyboard=keyboard)
        if message_id is not None:
            self._store.track_message(message_id, brief_id)
        if mode == "both":
            await cresset_mirror.ask_report(brief_id, text, already_delivered, mode=mode)

    async def send_brief_message(self, brief_id: str, text: str) -> None:
        """Send backend-authored action progress into an existing brief."""
        self._store.append_turn(brief_id, "loremaster", text)
        message_id = await self._send(text)
        if message_id is not None:
            self._store.track_message(message_id, brief_id)

    async def propose_new(
        self,
        instruction: str,
        message_context: str,
        via_dictation: bool = False,
        message_metadata: dict | None = None,
    ) -> tuple[str, str | None, str | None]:
        brief_id = self._store.create_brief(
            message_context, via_dictation=via_dictation, message_metadata=message_metadata
        )
        self._store.append_turn(brief_id, "user", instruction)
        result = await self._advance([], message_context, instruction, via_dictation)
        await self._apply_brief_result(brief_id, result)
        brief = self._store.get_brief(brief_id)
        changes = brief.get("changes", [])
        summary = "; ".join(self._change_text(change) for change in changes) or None
        return brief_id, summary, brief["action"]

    async def _apply_brief_result(self, brief_id: str, result: dict) -> None:
        """Send Loremaster's turn and update brief state - shared by the
        first message in a brief and every reply after it, including a reply
        to an already-resolved brief. Status only ever means "what the last
        round settled on" - open while a question or proposal awaits an
        answer, resolved once something's been decided or explained - never
        a lock on whether the brief can still be worked. Clearing changes/
        action/caveat on every resolution (not just via resolve_brief, which
        also drops any now-unneeded raw message copy) matters here more than
        it used to: a later reply's own "yes"/"no" shorthand must never land
        on a stale proposal from a round that already resolved one way or
        the other."""
        question = result["question"]
        reply = result.get("reply")
        changes = result["changes"]
        action = result["action"]
        caveat = result["caveat"]
        intro = result.get("intro") or reply
        if question:
            self._store.update_brief(brief_id, status="open", changes=[], action=None, caveat=None)
            text = f"❓ {question}"
            self._store.append_turn(brief_id, "loremaster", text)
            message_id = await self._send(text)
        elif changes or action:
            self._store.update_brief(brief_id, status="open", changes=changes, action=action, caveat=caveat)
            text = self._proposal_text(
                changes, action, caveat,
                (self._store.get_brief(brief_id).get("message_metadata") or {}).get("recipient_email"),
            )
            summary = text
            if intro:
                text = f"{intro}\n\n{text}"
            self._store.append_turn(brief_id, "loremaster", text)
            turns = len(self._store.get_brief(brief_id).get("history", []))
            mode = await cresset_mirror.delivery_mode()
            if mode == "cresset" and await cresset_mirror.ask_proposal(brief_id, turns, summary, mode=mode):
                return
            keyboard = {
                "inline_keyboard": [[
                    {"text": "✅ Approve", "callback_data": f"approve:{brief_id}"},
                    {"text": "❌ Discard", "callback_data": f"discard:{brief_id}"},
                ]]
            }
            message_id = await self._send(
                text + "\n\nTap a button, or reply to THIS message with feedback.", keyboard=keyboard
            )
            if mode == "both":
                await cresset_mirror.ask_proposal(brief_id, turns, summary, mode=mode)
        elif caveat or reply:
            # Nothing proposable, but there's something worth saying - either
            # a direct answer to what the recipient just asked (e.g. whether
            # an earlier action actually happened), a heads-up that part of
            # the request isn't achievable, or both. Saying nothing here is
            # exactly the failure mode this exists to close: the recipient
            # asking a plain question and getting a generic "nothing to add
            # or do" instead of a real answer.
            text = "\n\n".join(part for part in (reply, f"⚠️ {caveat}" if caveat else None) if part)
            self._store.append_turn(brief_id, "loremaster", text)
            self._store.resolve_brief(brief_id)
            self._store.update_brief(brief_id, changes=[], action=None, caveat=None)
            message_id = await self._send(text)
        else:
            text = "Got it - nothing to add or do."
            self._store.append_turn(brief_id, "loremaster", text)
            self._store.resolve_brief(brief_id)
            self._store.update_brief(brief_id, changes=[], action=None, caveat=None)
            message_id = await self._send(text)
        if message_id is not None:
            self._store.track_message(message_id, brief_id)

    @staticmethod
    def _change_text(change: dict) -> str:
        if change["kind"] == "sender_list":
            return f"{change['list']}: {change['selector']}"
        if change["kind"] == "semantic_rule":
            return f"semantic {change['disposition']}: {change['rule']}"
        if change["kind"] == "custom_action":
            native = f" (folder: {change['native_folder']})" if change.get("native_folder") else ""
            return f"custom action for {change['selector']}: {change['instruction']}{native}"
        if change["kind"] == "blacklist_pattern":
            return f"blacklist pattern: {change['pattern']}"
        return "unknown filtering change"

    def _proposal_text(
        self,
        changes: list[dict],
        action: str | None,
        caveat: str | None,
        recipient_email: str | None = None,
    ) -> str:
        plural = "s" if len(changes) > 1 else ""
        if changes and action:
            lines = [f"Mercury: standing change{plural} + action proposed"]
        elif changes:
            lines = [f"Mercury: standing change{plural} proposed"]
        else:
            lines = ["Mercury: action proposed", f"Action: {action}"]
        for change in changes:
            lines.append(f"Standing change: {self._change_text(change)}")
        if changes and action:
            lines.append(f"Action: {action}")
        if action and action.upper().startswith("UNSUBSCRIBE"):
            lines.append(
                f"Address to unsubscribe: {recipient_email}"
                if recipient_email
                else "Address to unsubscribe: none found, so a form that asks for one will fail"
            )
        if caveat:
            lines.append(f"\n⚠️ {caveat}")
        return "\n".join(lines)

    async def _send(self, text: str, keyboard: dict | None = None) -> int | None:
        # Telegram rejects a message over ~4096 characters outright - an
        # agent's own report of what it did (e.g. every message it deleted)
        # can easily run longer than that, and an unhandled 400 here used to
        # mean the recipient never found out the action even ran.
        truncated = len(text) > TELEGRAM_TEXT_LIMIT
        payload = {
            "chat_id": self._chat_id,
            "text": text[:TELEGRAM_TEXT_LIMIT] + ("\n... (truncated)" if truncated else ""),
        }
        if keyboard:
            payload["reply_markup"] = json.dumps(keyboard)
        try:
            async with httpx.AsyncClient(timeout=15) as client:
                resp = await client.post(f"{self._api}/sendMessage", json=payload)
                resp.raise_for_status()
                return resp.json()["result"]["message_id"]
        except Exception as exc:
            logger.error("Telegram send failed: %s", exc)
            event_log.log_event("admin_log", {
                "at": datetime.now(timezone.utc).isoformat(),
                "event": "telegram_send_failed",
                "detail": f"{exc}",
            })
            await self._send_fallback_notice()
            return None

    async def _send_fallback_notice(self) -> None:
        # A separate, minimal request rather than a recursive _send() call -
        # it must not depend on the same payload that just failed.
        try:
            async with httpx.AsyncClient(timeout=15) as client:
                await client.post(f"{self._api}/sendMessage", json={
                    "chat_id": self._chat_id,
                    "text": "Mercury could not report back on its last action - check the dashboard's Recent Actions for what happened.",
                })
        except Exception as exc:
            logger.error("Telegram fallback notice also failed: %s", exc)

    async def _answer_callback(self, callback_query_id: str, text: str = "") -> None:
        async with httpx.AsyncClient(timeout=15) as client:
            try:
                await client.post(
                    f"{self._api}/answerCallbackQuery",
                    json={"callback_query_id": callback_query_id, "text": text},
                )
            except Exception:
                pass

    async def handle_relayed_update(self, update: dict) -> None:
        """Entry point for an update Telegram delivered to someone else's
        getUpdates connection and that process forwarded here instead - the
        counterpart to poll_forever() when this process must not hold the
        bot's own receive side (see MERCURY_TELEGRAM_POLLING_ENABLED). Takes
        the same shape as a single Telegram Update object, trimmed to
        whichever of `message`/`callback_query` and their fields
        _handle_update actually reads, plus a top-level `chat_id`.

        The forwarder sees every update in every chat the bot is in, so an
        update without this chat's id is dropped: Telegram numbers messages
        per chat, and a reply in some other chat can carry a message_id that
        Mercury sent here. A relayed reply to a message Mercury never sent is
        dropped too, since it was addressed to the forwarder, and guessing the
        newest open brief would turn a "yes" meant for it into an approval."""
        if str(update.get("chat_id")) != str(self._chat_id):
            return
        await self._handle_update(update, fall_back_to_open_brief=False)

    async def poll_forever(self) -> None:
        async with httpx.AsyncClient(timeout=40) as client:
            while True:
                try:
                    resp = await client.get(
                        f"{self._api}/getUpdates",
                        params={
                            "offset": self._offset,
                            "timeout": 30,
                            "allowed_updates": json.dumps(["message", "callback_query"]),
                        },
                    )
                    resp.raise_for_status()
                    for update in resp.json().get("result", []):
                        self._offset = update["update_id"] + 1
                        await self._handle_update(update)
                except asyncio.CancelledError:
                    raise
                except Exception:
                    # An update already off self._offset (a callback tap, a
                    # reply) is not retried by Telegram, so an exception
                    # anywhere in handling it used to vanish here with
                    # nothing logged and nothing sent - the recipient's last
                    # signal was that something was "working on it", forever.
                    logger.exception("poll_forever: update handling failed")
                    await asyncio.sleep(5)

    async def _handle_update(self, update: dict, fall_back_to_open_brief: bool = True) -> None:
        callback = update.get("callback_query")
        if callback:
            await self._handle_callback(callback)
            return

        message = update.get("message")
        if not message:
            return
        reply_to = message.get("reply_to_message")
        if not reply_to:
            return
        reply_text = (message.get("text") or "").strip()
        if not reply_text:
            return

        brief_id = self._store.brief_for_message(reply_to["message_id"])
        if not brief_id and not fall_back_to_open_brief:
            return
        if not brief_id:
            # A reply to a message Mercury never tracked - too old to still
            # be in the index, or a reply to something Loremaster said
            # rather than Mercury - should still land somewhere rather than
            # vanish silently. The newest open brief is the only reasonable
            # guess for what a reply like that is actually about.
            brief_id = self._store.most_recent_open_brief()
            if not brief_id:
                return
        brief = self._store.get_brief(brief_id)
        if not brief:
            return

        # A pending proposal's own yes/no shorthand only applies while it's
        # still actually pending - once resolved, "yes"/"no" is just another
        # reply to reinterpret (e.g. "yes" answering an unrelated question),
        # not a stale re-trigger of a proposal already committed or discarded.
        lowered = reply_text.lower()
        if brief["status"] == "open" and (brief.get("changes") or brief.get("action")):
            if lowered in ("yes", "y", "approve", "approved"):
                await self._approve(brief_id, brief)
                return
            if lowered in ("no", "n", "reject", "rejected", "discard"):
                await self._discard(brief_id, brief)
                return
        await self._continue_brief(brief_id, brief, reply_text)

    async def _continue_brief(self, brief_id: str, brief: dict, reply_text: str) -> None:
        """Re-interprets the whole brief - whether it's still open or was
        already resolved - in light of a new reply. A brief is never a dead
        end: this never force-abandons an unresolved one on a round count,
        and a "resolved" one is just the last outcome, not a lock - the
        recipient not being satisfied with it is exactly the case this
        needs to keep handling for real, not just talk through."""
        self._store.append_turn(brief_id, "user", reply_text)
        self._store.update_brief(brief_id, rounds=brief.get("rounds", 0) + 1)
        result = await self._advance(brief["history"], brief["message_context"], reply_text, brief.get("via_dictation", False))
        await self._apply_brief_result(brief_id, result)

    async def _handle_callback(self, callback: dict) -> None:
        data = callback.get("data", "")
        callback_id = callback["id"]
        kind, _, ref = data.partition(":")

        if kind in ("approve", "discard"):
            brief_id = ref
            brief = self._store.get_brief(brief_id)
            if not brief or brief["status"] == "resolved":
                await self._answer_callback(callback_id, "Already handled.")
                return
            if kind == "approve":
                await self._answer_callback(callback_id, "Approved")
                await self._approve(brief_id, brief)
            else:
                await self._answer_callback(callback_id, "Discarded")
                await self._discard(brief_id, brief)
            return

        if kind == "decision":
            decision, _, brief_id = ref.partition(":")
            if not self._can_decide_message(brief_id, decision):
                await self._answer_callback(callback_id, "Already handled.")
                return
            await self._answer_callback(callback_id, "Dismissed" if decision == "dismiss" else "Approved")
            await self._decide_message(brief_id, decision)
            return

        await self._answer_callback(callback_id)

    def _can_decide_message(self, brief_id: str, decision: str) -> bool:
        brief = self._store.get_brief(brief_id)
        return bool(
            decision in ("unsubscribe", "soft", "hard", "deliver", "dismiss")
            and brief
            and brief["status"] != "resolved"
            and not brief.get("message_decision")
        )

    async def _decide_message(self, brief_id: str, decision: str) -> None:
        brief = self._store.get_brief(brief_id)
        self._store.update_brief(brief_id, message_decision=decision)
        await self._run_message_decision(brief_id, brief, decision)

    async def apply_cresset_answer(self, brief_id: str, tag: str, option_id: str) -> str:
        """This method runs the button the owner picked in Cresset, the owner's notification hub, through the same code a Telegram button tap runs and returns `applied`, `stale`, or `unavailable`. The tag names the kind of decision, with `p<N>` for a proposal sent when the brief held N turns and `report` for a flagged-message report. A proposal answer returns `stale` if the brief now holds a different number of turns than N, because the proposal changed after it was sent and an old answer cannot approve the newer proposal. The result is `unavailable` if the brief no longer exists, if the brief is already resolved (for example by a tap in Telegram), or if option_id is not one of the known buttons."""
        if tag == "report":
            if not self._can_decide_message(brief_id, option_id):
                return "unavailable"
            await self._decide_message(brief_id, option_id)
            return "applied"
        if tag.startswith("p") and tag[1:].isdigit():
            brief = self._store.get_brief(brief_id)
            if not brief or brief["status"] == "resolved":
                return "unavailable"
            if len(brief.get("history", [])) != int(tag[1:]):
                return "stale"
            if await self.resolve_proposal(brief_id, option_id):
                return "applied"
        return "unavailable"

    def pending_proposals(self) -> list[dict]:
        """The proposals waiting on Approve or Discard, in a form a web page can
        show: what would change, what would run, and the instruction that
        started it. The flagged message itself is left out."""
        pending = []
        for brief_id, brief in self._store.open_proposals():
            history = brief.get("history", [])
            first_user = next((turn["text"] for turn in history if turn["speaker"] == "user"), "")
            pending.append({
                "id": brief_id,
                "created_at": brief.get("created_at", 0.0),
                "instruction": first_user[:300],
                "changes": [self._change_text(change) for change in brief.get("changes", [])],
                "action": brief.get("action"),
                "caveat": brief.get("caveat"),
                "has_rule": any(c.get("kind") == "semantic_rule" for c in brief.get("changes", [])),
            })
        return pending

    async def resolve_proposal(self, brief_id: str, decision: str) -> bool:
        """Runs the Approve or Discard button for a proposal without a Telegram
        tap. False when the brief is gone, resolved, or holds nothing to decide."""
        brief = self._store.get_brief(brief_id)
        if (
            decision not in ("approve", "discard")
            or not brief
            or brief["status"] == "resolved"
            or not (brief.get("changes") or brief.get("action"))
        ):
            return False
        if decision == "approve":
            await self._approve(brief_id, brief)
        else:
            await self._discard(brief_id, brief)
        return True

    async def deliver_brief(self, brief_id: str) -> bool:
        """Runs the Deliver button for a brief without a Telegram tap. False
        when the brief is gone, resolved, or already decided."""
        brief = self._store.get_brief(brief_id)
        if not brief or brief["status"] == "resolved" or brief.get("message_decision"):
            return False
        self._store.update_brief(brief_id, message_decision="deliver")
        await self._run_message_decision(brief_id, brief, "deliver_only")
        return True

    async def _run_message_decision(self, brief_id: str, brief: dict, decision: str) -> None:
        if decision in ("unsubscribe", "deliver", "deliver_only"):
            await self._send("Approved - working on it now...")
        try:
            outcome, followup_change = await self._execute_message_decision(
                decision, brief, brief_id
            )
        except Exception as exc:
            self._store.update_brief(brief_id, message_decision=None)
            outcome = f"Decision failed: {type(exc).__name__}: {exc}. You can try again."
            self._store.append_turn(brief_id, "loremaster", outcome)
            message_id = await self._send(outcome)
            if message_id is not None:
                self._store.track_message(message_id, brief_id)
            return
        self._store.forget_raw_message(brief_id)
        self._store.append_turn(brief_id, "loremaster", outcome)
        message_id = await self._send(outcome)
        if message_id is not None:
            self._store.track_message(message_id, brief_id)

        followup_changes = (
            followup_change if isinstance(followup_change, list)
            else [followup_change] if followup_change else []
        )
        if followup_changes:
            await self._apply_brief_result(brief_id, {
                "question": None,
                "changes": followup_changes,
                "action": None,
                "caveat": None,
                "intro": self._followup_intro(followup_changes),
            })
        else:
            self._store.resolve_brief(brief_id)
            self._store.update_brief(brief_id, changes=[], action=None, caveat=None)

    @staticmethod
    def _followup_intro(changes: list[dict]) -> str:
        """The question that introduces a follow-up proposal after an action."""
        if len(changes) == 1 and changes[0]["kind"] == "sender_list":
            change = changes[0]
            return f"Also add {change['selector']} to the {change['list']} going forward?"
        return (
            "Unsubscribing was not possible safely, so here are ways to block this "
            "sender going forward. Approve adds everything listed; to keep only one, "
            "reply to this message saying which."
        )

    async def _approve(self, brief_id: str, brief: dict) -> None:
        result_lines = []
        followup_changes = []
        action_failed = False
        for change in brief.get("changes", []):
            await self._finalize(change, "filtering_proposal")
            result_lines.append(f"Standing change added: {self._change_text(change)}")
        if brief.get("action"):
            # The action itself (a real agent call - browsing, mailbox work)
            # can take a while; an instant chat message here matters more
            # than the answerCallbackQuery toast, which is easy to miss.
            await self._send("Approved - working on it now...")
            recipient_email = brief.get("message_metadata", {}).get("recipient_email")
            try:
                outcome, followup = await self._execute_action(
                    brief["action"], brief["message_context"], brief_id, recipient_email
                )
            except Exception as exc:
                # An unhandled exception here used to propagate up into
                # poll_forever's blanket per-update try/except, which just
                # sleeps and moves on with no log line and nothing sent to
                # Telegram - the action's own live progress updates (from
                # the browsing agent's own Telegram capability) would arrive
                # and then just stop, forever, with no final word. The brief
                # stays open on its original action so approving again retries
                # the same thing rather than needing to be re-proposed.
                logger.error("Approved action failed for brief %s: %s", brief_id, exc)
                outcome = f"Action failed: {type(exc).__name__}: {exc}. You can try approving again."
                followup = None
                action_failed = True
            result_lines.append(outcome)
            if (
                followup
                and followup.get("kind") == "bounce_decision"
                and followup.get("recommendation") == "hard"
            ):
                followup_changes.append({
                    "kind": "sender_list",
                    "list": "blacklist",
                    "selector": followup["domain"],
                })
                if followup.get("semantic_rule"):
                    followup_changes.append({
                        "kind": "semantic_rule",
                        "disposition": followup.get("semantic_disposition", "550"),
                        "rule": followup["semantic_rule"],
                    })
        if not result_lines:
            result_lines.append("Approved, but there was nothing to add or do.")
        text = "\n".join(result_lines)
        self._store.append_turn(brief_id, "loremaster", text)
        message_id = await self._send(text)
        if message_id is not None:
            self._store.track_message(message_id, brief_id)
        if action_failed:
            # Leave the brief open on its original action untouched - a
            # failed attempt is not a resolved one, and approving again (or
            # replying "yes") should retry the same action rather than
            # needing to be re-proposed from scratch.
            self._store.update_brief(brief_id, status="open", changes=[])
        elif followup_changes:
            await self._apply_brief_result(brief_id, {
                "question": None,
                "changes": followup_changes,
                "action": None,
                "caveat": None,
                "intro": self._followup_intro(followup_changes),
            })
        else:
            self._store.resolve_brief(brief_id)
            self._store.update_brief(brief_id, changes=[], action=None, caveat=None)

    async def _discard(self, brief_id: str, brief: dict) -> None:
        self._store.resolve_brief(brief_id)
        self._store.update_brief(brief_id, changes=[], action=None, caveat=None)
        discarded = "; ".join(
            self._change_text(change) for change in brief.get("changes", [])
        ) or brief.get("action")
        text = f"Discarded: {discarded}"
        self._store.append_turn(brief_id, "loremaster", text)
        message_id = await self._send(text)
        if message_id is not None:
            self._store.track_message(message_id, brief_id)
