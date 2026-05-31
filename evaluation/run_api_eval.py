#!/usr/bin/env python3
"""Run API-level end-to-end checks through FastAPI routes."""

import os
import sys
import tempfile
import asyncio
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import httpx

from app import database as db
from app import main


def assert_ok(response, label: str):
    if response.status_code >= 400:
        raise AssertionError(f"{label} failed: {response.status_code} {response.text}")
    return response.json()


async def register(client: httpx.AsyncClient, username: str, password: str, display_name: str, family_name: str = "Home"):
    return assert_ok(
        await client.post(
            "/api/register",
            json={
                "username": username,
                "password": password,
                "display_name": display_name,
                "family_name": family_name,
            },
        ),
        f"register {username}",
    )


async def register_with_invite(client: httpx.AsyncClient, username: str, password: str, display_name: str, invite_code: str):
    return assert_ok(
        await client.post(
            "/api/register",
            json={
                "username": username,
                "password": password,
                "display_name": display_name,
                "invite_code": invite_code,
            },
        ),
        f"join {username}",
    )


async def login(client: httpx.AsyncClient, username: str, password: str):
    return assert_ok(
        await client.post("/api/login", json={"username": username, "password": password}),
        f"login {username}",
    )


async def chat(client: httpx.AsyncClient, text: str, mode: str = "auto"):
    return assert_ok(
        await client.post("/chat", json={"text": text, "mode": mode}),
        f"chat {text}",
    )


async def run_family_assignment_flow() -> None:
    transport = httpx.ASGITransport(app=main.app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as alice:
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as supriya:
            await register(alice, "aliceapi", "secret", "Alice", "Home")
            invite = assert_ok(
                await alice.post("/api/family/invites", json={"role": "member"}),
                "create invite",
            )
            await register_with_invite(supriya, "supriya", "secret", "Supriya", invite["code"])

            created = await chat(
                alice,
                "remind supriya to buy vegetables before leaving for home",
            )
            if created["intent"] != "STORE_REMINDER":
                raise AssertionError(f"expected STORE_REMINDER, got {created}")
            if "Added a reminder" not in created["reply"]:
                raise AssertionError(f"expected reminder creation reply, got {created['reply']}")

            await login(supriya, "supriya", "secret")
            early_supriya_reply = await chat(supriya, "I am leaving for home")
            if "Please reply with" in early_supriya_reply["reply"]:
                raise AssertionError("alice's pending duration prompt leaked into supriya's chat")
            if "You need to buy vegetables" not in early_supriya_reply["reply"]:
                raise AssertionError(f"assignee reply was not personalized: {early_supriya_reply['reply']}")
            await chat(supriya, "keep")

            # Complete Alice's duration follow-up after Supriya has already used her own pending state.
            await chat(alice, "forever")

            supriya_reply = await chat(supriya, "I am leaving for home")
            if "You need to buy vegetables" not in supriya_reply["reply"]:
                raise AssertionError(f"assignee reply was not personalized: {supriya_reply['reply']}")

            alice_reply = await chat(alice, "I am leaving for home")
            if "You asked supriya to buy vegetables" not in alice_reply["reply"]:
                raise AssertionError(f"creator reply was not assignment-aware: {alice_reply['reply']}")

            dashboard = assert_ok(await alice.get("/api/dashboard"), "dashboard")
            if dashboard["counts"]["family_members"] != 2:
                raise AssertionError(f"expected 2 family members, got {dashboard['counts']['family_members']}")
            if not dashboard["reminders"]:
                raise AssertionError("expected family reminder in dashboard")

            search = assert_ok(await alice.get("/api/search", params={"q": "home vegetables task"}), "semantic search")
            if not any(result["type"] == "reminder" and result["title"] == "buy vegetables" for result in search["results"]):
                raise AssertionError(f"semantic search did not find assigned reminder: {search}")

            done_reply = await chat(alice, "done")
            if "marked those reminders as completed" not in done_reply["reply"]:
                raise AssertionError(f"done reply did not complete reminders: {done_reply['reply']}")

            completed_dashboard = assert_ok(await alice.get("/api/dashboard"), "dashboard after done")
            if completed_dashboard["reminders"]:
                raise AssertionError("expected done reminder to be removed from pending dashboard")


def main_cli() -> int:
    original_db_path = db.DB_PATH
    with tempfile.TemporaryDirectory() as tempdir:
        db.DB_PATH = os.path.join(tempdir, "api-eval.db")
        try:
            db.init_db()
            main.clear_all_pending_state()
            asyncio.run(run_family_assignment_flow())
        finally:
            main.clear_all_pending_state()
            db.DB_PATH = original_db_path

    print("API eval passed: family assignment flow")
    return 0


if __name__ == "__main__":
    raise SystemExit(main_cli())
