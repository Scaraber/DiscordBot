# main.py

import os
import discord
import asyncio
from dotenv import load_dotenv

# from ai_agent.agent import Agent
from ai_agent.personality_handler import PersonalityHandler
# from discord_scripts.discord_bot import DiscordBot
# from llm_agent.api_handler import ApiHandler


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

    # api_handler = ApiHandler()

    # intents = discord.Intents.default()
    # intents.message_content = True

    # bot = DiscordBot(intents=intents, api_handler=api_handler)

    # await bot.start(DISCORD_TOKEN)
    personality_handler = PersonalityHandler()
    # print(personality_handler.get_all_personalities())

if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("\nBot shutting down.")
