# main.py

import os
import discord
import asyncio
from dotenv import load_dotenv

from llm_agent.agent import Agent
from discord_scripts.discord_bot import DiscordBot
from llm_agent.api_handler import ApiHandler


async def main():
    """
    Main function to configure and run the application.
    This function orchestrates the setup of the agent and the Discord bot.
    """
    # Load environment variables from a .env file in the project root
    load_dotenv()
    DISCORD_TOKEN = os.getenv("DISCORD_TOKEN")
    if not DISCORD_TOKEN:
        print("Error: DISCORD_TOKEN not found in .env file. Bot cannot start.")
        return

    # 1. Configure the Agent's parameters
    api_handler = ApiHandler()
    # MODEL_NAME = "gemini-2.5-flash-lite"
    # agent_prompt_path = "src/llm_agent/prompts/test_promt.txt"
    # AGENT_PROMPT_TEMPLATE = open(agent_prompt_path, "r").read()

    # 2. Create an instance of the Agent

    # 3. Configure the Discord Bot's intents
    intents = discord.Intents.default()
    intents.message_content = True

    # 4. Create the bot instance, injecting the agent as a dependency
    bot = DiscordBot(intents=intents, api_handler=api_handler)

    # 5. Start the bot
    await bot.start(DISCORD_TOKEN)

if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("\nBot shutting down.")
