#!/usr/bin/env python3
from __future__ import annotations
import asyncio
import json
import os
import sys
from pathlib import Path
from google.genai import types

# Ensure workspace root is in python path
sys.path.append(str(Path(__file__).parent.parent))

from google.adk.runners import Runner
from google.adk.sessions.sqlite_session_service import SqliteSessionService
from google.adk.memory.in_memory_memory_service import InMemoryMemoryService
from google.adk.events import Event

from prescription_agent.agent import app
from prescription_agent.telemetry import logger

# Constants
DB_PATH = "prescription_session.db"
MEMORIES_PATH = "patient_clinical_memories.json"

def pre_populate_clinical_memories():
    """Pre-populates long-term clinical memories to demonstrate memory search functionality."""
    mem_file = Path(MEMORIES_PATH)
    if not mem_file.exists():
        initial_data = {
            "PAT-99221": [
                "Patient preferred pharmacy: Walgreens (PHARM-WALGREENS-01)",
                "Patient has a documented drug allergy: Penicillin (causes severe rash)"
            ]
        }
        mem_file.write_text(json.dumps(initial_data, indent=2), "utf-8")
        logger.info(f"Pre-populated long-term clinical memories file: {MEMORIES_PATH}")

def print_event(event: Event):
    """Formats and prints events to showcase internal tool calls and outputs."""
    # 1. Print Thoughts
    if event.content and event.content.parts:
        for part in event.content.parts:
            if part.thought:
                print(f"\n🧠 [Thought]: {part.thought.strip()}")

    # 2. Print Tool Calls
    func_calls = event.get_function_calls()
    if func_calls:
        for call in func_calls:
            print(f"🔧 [Tool Call]: {call.name}({call.args})")

    # 3. Print Tool Responses
    func_responses = event.get_function_responses()
    if func_responses:
        for resp in func_responses:
            print(f"↩️ [Tool Response]: {resp.name} -> {resp.response}")

    # 4. Print User-Facing Messages
    if event.content and event.content.parts:
        for part in event.content.parts:
            if part.text:
                author = event.author or event.node_name or "Coordinator"
                if author.lower() != "user":
                    print(f"\n👩‍⚕️ [{author}]: {part.text.strip()}")

async def run_chat_session(session_id: str, user_id: str):
    """Runs a single interactive conversation session using SQLite session service."""
    # Pre-populate some patient preferences
    pre_populate_clinical_memories()

    print("\n" + "=" * 80)
    print(f"🔄 Initializing ADK Runner with SqliteSessionService")
    print(f"📁 Session DB Path: {DB_PATH}")
    print(f"🆔 Session ID: {session_id} | User ID: {user_id}")
    print("=" * 80 + "\n")

    # Construct the persistent SQLite session service and in-memory memory service
    session_service = SqliteSessionService(db_path=DB_PATH)
    memory_service = InMemoryMemoryService()

    # Construct standard runner wrapping our app configuration
    runner = Runner(
        app=app,
        session_service=session_service,
        memory_service=memory_service,
        auto_create_session=True
    )

    print("💬 Type 'exit' or 'quit' to save session and close. Type 'status' to see DB contents.")
    print("Clinical Rx Coordinator is ready to personal care and assist you.\n")

    # Check if this session already exists in DB to notify the user
    try:
        existing_session = await session_service.get_session(app_name=app.name, user_id=user_id, session_id=session_id)
        if existing_session and len(existing_session.events) > 0:
            print(f"ℹ️ Welcome back! Restored {len(existing_session.events)} events from persistent SQLite session state.")
            # Let's print the last agent response to refresh context
            last_agent_event = next((e for e in reversed(existing_session.events) if e.author.lower() not in ("user", "")), None)
            if last_agent_event and last_agent_event.content and last_agent_event.content.parts:
                for part in last_agent_event.content.parts:
                    if part.text:
                        print(f"👩‍⚕️ [Last message]: {part.text.strip()}")
    except Exception:
        # Session doesn't exist yet, which is fine
        pass

    while True:
        try:
            user_input = input("\n👤 [User]: ").strip()
        except (KeyboardInterrupt, EOFError):
            print("\nExiting session...")
            break

        if not user_input:
            continue

        if user_input.lower() in ("exit", "quit"):
            print("\nPersistent conversational session state saved to SQLite database successfully. Goodbye!")
            break

        if user_input.lower() == "status":
            print("\n" + "-" * 50)
            print("📊 CURRENT PERSISTENT SQLITE SESSION STATE:")
            session = await session_service.get_session(app_name=app.name, user_id=user_id, session_id=session_id)
            print(f"  - App Name: {session.app_name}")
            print(f"  - Session ID: {session.id}")
            print(f"  - Total Events Stored: {len(session.events)}")
            if len(session.events) > 0:
                print("  - Conversation Timeline:")
                for e in session.events:
                    sender = e.author or e.node_name or "System"
                    msg_text = ""
                    if e.content and e.content.parts:
                        msg_text = " ".join([p.text for p in e.content.parts if p.text])
                    if not msg_text and e.actions.function_calls:
                        msg_text = f"Tool Call: {[c.name for c in e.actions.function_calls]}"
                    if not msg_text and e.actions.function_responses:
                        msg_text = f"Tool Response: {[r.name for r in e.actions.function_responses]}"
                    
                    print(f"    * [{sender}]: {msg_text[:100]}...")
            print("-" * 50)
            continue

        # Wrap user input into a types.Content object
        new_message = types.Content(
            role="user",
            parts=[types.Part.from_text(text=user_input)]
        )

        # Run the agent asynchronously, yielding trace events
        pending_confirmation_id = None
        pending_confirmation_tool = None
        pending_confirmation_args = None

        try:
            async for event in runner.run_async(
                user_id=user_id,
                session_id=session_id,
                new_message=new_message
            ):
                print_event(event)

                # Check if this event contains a request confirmation function call
                if event.content and event.content.parts:
                    for part in event.content.parts:
                        if part.function_call and part.function_call.name == "adk_request_confirmation":
                            pending_confirmation_id = part.function_call.id
                            fc_args = part.function_call.args or {}
                            orig_fc = fc_args.get("originalFunctionCall") or {}
                            pending_confirmation_tool = orig_fc.get("name", "route_to_pharmacy")
                            pending_confirmation_args = orig_fc.get("args", {})

            # Handle Human-in-the-Loop if triggered
            if pending_confirmation_id:
                print(f"\n⚠️  [HITL Human-In-The-Loop Confirmation Required] ⚠️")
                print(f"👉 Tool to execute: {pending_confirmation_tool}()")
                print(f"👉 Parameters: {pending_confirmation_args}")
                print(f"👉 Reason: Medication is high-stakes or quantity is large.")
                
                while True:
                    choice = input("\n👤 [User] - Confirm/Approve this action? (yes/no): ").strip().lower()
                    if choice in ("yes", "y", "approve", "confirm"):
                        confirmed = True
                        break
                    elif choice in ("no", "n", "reject", "deny"):
                        confirmed = False
                        break
                    else:
                        print("Please answer with 'yes' or 'no'.")
                
                confirmation_message = types.Content(
                    role="user",
                    parts=[
                        types.Part(
                            function_response=types.FunctionResponse(
                                name="adk_request_confirmation",
                                id=pending_confirmation_id,
                                response={"confirmed": confirmed, "hint": "User decision"}
                            )
                        )
                    ]
                )
                
                print(f"\n🔄 Sending Human-in-the-Loop decision (Confirmed = {confirmed})...")
                async for event in runner.run_async(
                    user_id=user_id,
                    session_id=session_id,
                    new_message=confirmation_message
                ):
                    print_event(event)

        except Exception as e:
            print(f"\n❌ Error during agent execution: {e}")

    # Explicitly close the runner resources
    await runner.close()

if __name__ == "__main__":
    session_id = os.getenv("SESSION_ID", "clinical-session-456")
    user_id = os.getenv("USER_ID", "provider-rodrigo")
    
    asyncio.run(run_chat_session(session_id, user_id))
