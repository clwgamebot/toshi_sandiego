import os
import time
import json
import praw
import requests
from collections import Counter

from dotenv import load_dotenv
load_dotenv()

# --- CONFIGURATION ---
REDDIT_CLIENT_ID = os.getenv("REDDIT_CLIENT_ID")
REDDIT_CLIENT_SECRET = os.getenv("REDDIT_CLIENT_SECRET")
REDDIT_USERNAME = os.getenv("REDDIT_USERNAME")
REDDIT_PASSWORD = os.getenv("REDDIT_PASSWORD")
SUBREDDIT = os.getenv("SUBREDDIT_NAME", "test")  # Change to your subreddit
GROQ_API_KEY = os.getenv("GROQ_API_KEY")
GROQ_API_URL = "https://api.groq.ai/v1/chat/completions"

# State file path
STATE_FILE = "toshi_case_state.json"

# Core fixed options
OPTIONS = {
    "1": "Look for Clues",
    "2": "Talk to Locals",
    "3": "Check Records",
    "4": "Travel to Another Location"
}

# Max locations per case
MAX_LOCATIONS = 10

# Time to wait for votes (in seconds)
VOTE_WAIT_SECONDS = 120 # 1 hour

# Initialize Reddit instance
reddit = praw.Reddit(
    client_id=REDDIT_CLIENT_ID,
    client_secret=REDDIT_CLIENT_SECRET,
    username=REDDIT_USERNAME,
    password=REDDIT_PASSWORD,
    user_agent="ToshiMysteryBot/1.0"
)

def load_state():
    if not os.path.isfile(STATE_FILE):
        return {}
    with open(STATE_FILE, "r") as f:
        return json.load(f)

def save_state(state):
    with open(STATE_FILE, "w") as f:
        json.dump(state, f, indent=2)

def groq_chat_completion(messages):
    headers = {
        "Authorization": f"Bearer {GROQ_API_KEY}",
        "Content-Type": "application/json"
    }
    payload = {
        "model": "mixtral-8x7b",
        "messages": messages,
        "temperature": 0.7,
        "max_tokens": 600,
        "top_p": 0.9,
        "frequency_penalty": 0,
        "presence_penalty": 0
    }
    response = requests.post(GROQ_API_URL, headers=headers, json=payload)
    response.raise_for_status()
    data = response.json()
    return data["choices"][0]["message"]["content"]

def create_opening_prompt():
    return (
        "You are the narrator of a whimsical detective story following Toshi, "
        "a beloved trickster cat who travels the world leaving surreal clues. "
        "Generate an intriguing mystery opening scene, describing a location and "
        "3 mysterious clues that point to where Toshi might be next. "
        "Make it vivid, playful, and leave room for player investigation."
    )

def create_option_prompt(location_name, option_name, history):
    return (
        f"You are narrating a scene at {location_name}. The players chose to '{option_name}'. "
        "Describe what happens next, including clues or interactions with locals. "
        "Use surreal, playful style appropriate for Toshi's trickster adventures. "
        "Incorporate elements from the prior story:\n"
        f"{history}\n"
        "Be concise but vivid."
    )

def create_travel_prompt(current_location, discovered_clues, history):
    return (
        f"Toshi is currently at {current_location}. Based on these clues: {discovered_clues}, "
        "suggest 3 plausible next locations where Toshi might have gone. "
        "Keep the list diverse and creative but plausible within the story. "
        "Also, describe a brief teaser sentence about each location for players."
    )

def format_story_intro(opening_scene, clues):
    clue_lines = "\n".join([f"- {clue}" for clue in clues])
    return (
        f"🌀 **Case Start** 🌀\n\n"
        f"{opening_scene}\n\n"
        f"✨ **Clues:**\n{clue_lines}\n\n"
        "What do you want to do next? Reply with the number of your choice:\n"
        "1️⃣ Look for Clues\n"
        "2️⃣ Talk to Locals\n"
        "3️⃣ Check Records\n"
        "4️⃣ Travel to Another Location\n\n"
        "You have 1 hour to decide!"
    )

def format_vote_prompt():
    return (
        "Players have 1 hour to vote on the next action by replying with the number (1-4). "
        "The bot will continue the story based on the most upvoted option."
    )

def post_daily_thread(subreddit, title, body):
    submission = subreddit.submit(title, selftext=body)
    return submission

def get_top_vote_comment(submission):
    submission.comments.replace_more(limit=0)
    comments = submission.comments.list()
    votes = Counter()
    for comment in comments:
        # Accept only comments that are exactly one of '1', '2', '3', or '4'
        content = comment.body.strip()
        if content in OPTIONS:
            votes[content] += comment.score
    if not votes:
        return None, None
    top_choice = votes.most_common(1)[0][0]
    return top_choice, votes

def run_bot():
    state = load_state()

    if state.get("active_case"):
        # Continue ongoing case
        case = state["active_case"]
        submission = reddit.submission(id=case["thread_id"])

        elapsed = time.time() - case["posted_at"]
        if elapsed < VOTE_WAIT_SECONDS:
            wait_time = int(VOTE_WAIT_SECONDS - elapsed)
            print(f"Waiting {wait_time}s for votes...")
            time.sleep(wait_time)

        # Count votes and get top choice
        top_choice, votes = get_top_vote_comment(submission)
        if not top_choice:
            print("No votes received, defaulting to option 1 (Look for Clues).")
            top_choice = "1"

        print(f"Top choice: {top_choice} - {OPTIONS[top_choice]}")
        
        # Generate narrative based on choice
        history_text = case.get("story_so_far", "")
        current_loc = case["current_location"]
        option_name = OPTIONS[top_choice]

        messages = [
            {"role": "system", "content": "You are a helpful narrative game master."},
            {"role": "user", "content": create_option_prompt(current_loc, option_name, history_text)}
        ]
        outcome = groq_chat_completion(messages)

        # Update discovered clues or locations based on option
        if top_choice == "4":  # Travel
            # Generate next locations based on clues discovered
            clues_text = case.get("discovered_clues", "no clues")
            messages = [
                {"role": "system", "content": "You are a helpful narrative game master."},
                {"role": "user", "content": create_travel_prompt(current_loc, clues_text, history_text)}
            ]
            travel_info = groq_chat_completion(messages)

            # Parse travel info: Expect 3 locations + teasers
            # For simplicity, parse by lines starting with numbers or dashes
            lines = travel_info.strip().split("\n")
            next_locations = []
            teasers = []
            for line in lines:
                if line.strip() and len(next_locations) < 3:
                    # Simplified extraction: Assume format "1. Location - teaser"
                    parts = line.split("-", 1)
                    if len(parts) == 2:
                        loc = parts[0].strip("1234567890. \t")
                        teaser = parts[1].strip()
                        next_locations.append(loc)
                        teasers.append(teaser)
                    else:
                        # fallback if no dash, just location name
                        loc = line.strip("1234567890. \t")
                        next_locations.append(loc)
                        teasers.append("")
            
            if not next_locations:
                # fallback locations if parsing failed
                next_locations = ["Venice", "Tokyo", "Cairo"]
                teasers = ["A watery maze city", "Neon-lit sprawling metropolis", "Land of ancient pyramids"]

            # Update game state with new location
            next_location = next_locations[0]  # pick first for simplicity

            # Append teaser to story
            outcome += f"\n\nNext possible destinations:\n" + "\n".join([f"- {loc}: {teaser}" for loc, teaser in zip(next_locations, teasers)])

            case["current_location"] = next_location
            case["discovered_clues"] = outcome  # Update clues to include new hints
            case["location_count"] += 1
        else:
            # Add new clues found or NPC talk results
            case["discovered_clues"] = case.get("discovered_clues", "") + "\n" + outcome

        # Update story so far
        case["story_so_far"] = history_text + "\n\n" + outcome

        # Reply to thread with outcome
        submission.reply(f"**Outcome of your choice ({option_name}):**\n\n{outcome}")

        # Check if max locations reached or "found Toshi" keyword triggered
        if case["location_count"] >= MAX_LOCATIONS or "Toshi found" in outcome.lower():
            submission.reply("🎉 The chase is over for today! Tune in tomorrow for a new adventure with Toshi the Cat!")
            state["active_case"] = None
        else:
            # Update state for next turn
            case["posted_at"] = time.time()
            state["active_case"] = case

        save_state(state)
        print("Case updated and saved.")

    else:
        # Start a new case
        subreddit = reddit.subreddit(SUBREDDIT)
        print("Generating new case opening...")

        messages = [
            {"role": "system", "content": "You are a creative storyteller."},
            {"role": "user", "content": create_opening_prompt()}
        ]
        opening_scene = groq_chat_completion(messages)

        # Extract clues (naively take 3 clue lines starting with dash or sentence endings)
        clues = []
        for line in opening_scene.split("\n"):
            line = line.strip()
            if line and (line.startswith("-") or len(clues) < 3):
                clues.append(line.lstrip("- ").strip())
            if len(clues) >= 3:
                break
        if len(clues) < 3:
            clues = ["A faint scent of fish", "Blue paw prints", "Whispers in the wind"]

        # Pick initial location from clues or fallback
        initial_location = "Venice"

        post_body = format_story_intro(opening_scene, clues)
        post_title = f"🕵️‍♂️ Where in the World is Toshi the Cat? Case #{int(time.time())}"

        submission = post_daily_thread(subreddit, post_title, post_body)
        print(f"Posted new case: {submission.url}")

        # Save state
        case = {
            "thread_id": submission.id,
            "posted_at": time.time(),
            "current_location": initial_location,
            "discovered_clues": "\n".join(clues),
            "location_count": 1,
            "story_so_far": opening_scene
        }
        state["active_case"] = case
        save_state(state)

if __name__ == "__main__":
    while True:
        try:
            run_bot()
        except Exception as e:
            print(f"Error: {e}")
        print("Sleeping for 60 seconds before next run...")
        time.sleep(60)
