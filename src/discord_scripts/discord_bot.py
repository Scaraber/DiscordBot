import discord
# from discord.ext import commands
import asyncio
import json
from typing import List

from google.api_core.exceptions import ResourceExhausted


class DiscordBot(discord.Client):
    """
    Custom Discord Client that uses an injected Agent instance to handle replies.
    """

    def __init__(self, *, intents: discord.Intents, api_handler):
        super().__init__(intents=intents)
        self.api_handler = api_handler
        self.llm_agent = self.api_handler.get_next_agent()

        if not self.llm_agent:
            print("❌ Critical Error: Agent instance was not provided to the bot.")
        else:
            print("✅ Agent instance successfully injected into the bot.")

    async def _get_reply_chain(self, message: discord.Message) -> List[str]:
        """
        Walks up a reply chain to retrieve the full conversation context.
        It also reformats each message in the chain to replace mentions.
        Returns a list of formatted messages.
        """
        if not message.reference:
            return []

        history = []
        current_message = message
        while current_message.reference:
            # fetch_message is used to ensure we get the full message object
            try:
                referenced_message = await message.channel.fetch_message(current_message.reference.message_id)

                # --- MODIFICATION HERE ---
                # Use the helper to clean the content of the historical message
                cleaned_content = self._replace_mentions(referenced_message)

                # Prepend the message to maintain chronological order (oldest first)
                formatted_message = f"{referenced_message.author.display_name}: {cleaned_content}"
                history.insert(0, formatted_message)
                current_message = referenced_message
            except (discord.NotFound, discord.HTTPException):
                # Message was deleted or is inaccessible
                break

        return history

    def _replace_mentions(self, message: discord.Message) -> str:
        """
        Replaces user and role mention IDs in a message with their actual names.
        e.g., '<@12345>' becomes '@Username'
        """
        content = message.content

        # Replace user mentions with their display names
        for user in message.mentions:
            content = content.replace(f'<@{user.id}>', f'@{user.display_name}')
            # Handles users with nicknames
            content = content.replace(
                f'<@!{user.id}>', f'@{user.display_name}')

        # Replace role mentions with the role name
        for role in message.role_mentions:
            content = content.replace(f'<@&{role.id}>', f'@{role.name}')

        return content.strip()

    async def on_ready(self):
        """Called when the bot is connected and ready."""
        print(f'Logged in as {self.user} (ID: {self.user.id})')
        print('------')
        print('Bot is online and ready to answer questions.')

    async def get_valid_llm_response(self, user_input, conversation_history, emoji_list):
        """
        Attempts to get a response from an LLM agent, retrying with a new agent
        if a ResourceExhausted error occurs.
        """
        while True:
            try:
                # 1. Attempt the operation with the current agent
                response = await self.loop.run_in_executor(
                    None,
                    self.llm_agent.generate_reply,
                    user_input,
                    conversation_history,
                    emoji_list
                )
                # If successful, break the loop and return the response
                return response

            except ResourceExhausted as e:
                print(
                    f"ResourceExhausted error: {e}. Attempting to get a new agent...")

                # 2. Get a new agent from the API handler
                new_agent = self.api_handler.get_next_agent()

                # 3. Check if a new agent was successfully set
                if new_agent is None:
                    print("No more LLM agents available. Aborting.")
                    # If no new agent, re-raise the error to terminate
                    raise e
                else:
                    # If a new agent is available, the loop will continue and retry
                    # the operation with the updated self.llm_agent.
                    print("Successfully switched to a new LLM agent. Retrying...")

            except Exception as e:
                # Handle other potential errors without retrying
                print(f"An unexpected error occurred: {e}")
                raise e

    async def on_message(self, message: discord.Message):
        """Handles incoming messages."""
        # Ignore messages from the bot itself
        if message.author == self.user:
            return

        # Check if the bot should respond (is mentioned or in a DM)
        if self.user.mentioned_in(message) or isinstance(message.channel, discord.DMChannel):

            # Verify the agent is available before proceeding
            if not self.llm_agent:
                await message.reply("Sorry, my AI brain is not available right now.")
                return

            # Show a "typing..." indicator and process the message
            async with message.channel.typing():
                # --- CONTEXT GATHERING ---
                # 1. Get the entire reply chain for context
                conversation_history = await self._get_reply_chain(message)

                # 2. Get the current user input with mentions replaced by names
                user_input = self._replace_mentions(message)

                print(
                    f"--- New Request from {message.author.display_name} ---")
                if conversation_history:
                    print(
                        f"Retrieved Reply Chain Context: {conversation_history}")
                print(f"Processed User Input: '{user_input}'")
                # --- END CONTEXT GATHERING ---

                server_emojis = self.emojis
                emoji_list = [
                    f":{emoji.name}:" for emoji in server_emojis]

                # Run the agent's blocking function in a separate thread
                loop = asyncio.get_running_loop()
                try:

                    # response = await loop.run_in_executor(
                    #     None,  # Use the default thread pool executor
                    #     self.llm_agent.generate_reply,
                    #     user_input,
                    #     conversation_history,
                    #     emoji_list
                    # )

                    response = await self.get_valid_llm_response(
                        user_input, conversation_history, emoji_list)

                    await message.reply(response)

                    # if reaction:
                    #     try:
                    #         await message.add_reaction(reaction)
                    #     except Exception as e:
                    #         print(f"Error adding reaction: {e}")
                except Exception as e:
                    print(f"An error occurred during agent execution: {e}")
                    await message.reply("I ran into an error trying to figure that out. Please try again.")
