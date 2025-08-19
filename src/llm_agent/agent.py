# agent.py

import os
from dotenv import load_dotenv
from langchain_google_genai import ChatGoogleGenerativeAI
from langchain.prompts import PromptTemplate
from langchain.agents import Tool, AgentExecutor, create_react_agent
from langchain_tavily import TavilySearch
from pydantic import BaseModel, Field
from typing import Optional
from google.api_core.exceptions import ResourceExhausted


class ResponseFormatter(BaseModel):
    """Always use this tool to structure your response to the user."""
    answer: str = Field(description="The response to the user's message")
    reaction: Optional[str] = Field(
        description="An optional emoji reaction to the user's message. Only provide a reaction if it is appropriate. Otherwise, this should be null.")


class Agent:
    """
    A class to encapsulate the LangChain agent setup and execution.

    Initializes the agent with API keys, a specific model, and a prompt template.
    """

    def __init__(self, model_name: str, google_api_key: str, emoji_list: list = None):
        """
        Initializes the agent.

        Args:
            model_name (str): The name of the Google Generative AI model to use (e.g., "gemini-1.5-flash").
            prompt_template (str): The template string for the agent's prompt.
        """
        # Load environment variables from a .env file
        load_dotenv()

        # --- API Key and Environment Setup ---
        # google_api_key = os.getenv("GOOGLE_API_KEY")
        tavily_api_key = os.getenv("TAVILY_API_KEY")
        langsmith_api_key = os.getenv("LANGSMITH_API_KEY")

        # if not google_api_key or not tavily_api_key:
        #     raise ValueError(
        #         "GOOGLE_API_KEY and TAVILY_API_KEY must be set in the .env file.")

        # Optional: Configure LangSmith for tracing if the API key is provided
        if langsmith_api_key:
            os.environ["LANGCHAIN_TRACING_V2"] = "true"
            os.environ["LANGCHAIN_API_KEY"] = langsmith_api_key

        # --- LLM and Tool Initialization ---
        # Initialize the language model
        self.llm = ChatGoogleGenerativeAI(
            model=model_name,
            google_api_key=google_api_key,
            temperature=0.1  # Lower temperature for more predictable responses
        )

        # Initialize the search tool
        search = TavilySearch()
        search_tool = Tool(
            name="tavily_search",
            func=search.run,
            description="A powerful search engine for finding real-time information about current events, news, and people. Use this for any questions that require up-to-date information."
        )

        # Create the new tool for changing personality
        update_prompt = self.update_prompt
        prompt_update_tool = Tool(
            name="update_system_prompt",
            func=update_prompt,
            description="Modifies the AI's core instructions or system prompt. Use this when the user provides specific, detailed instructions on how to behave, what persona to adopt, or what rules to follow. The entire text of the new instructions should be passed as the argument."
        )

        # Tool for resetting personality back to original.
        reset_prompt = self.reset_prompt
        prompt_reset_tool = Tool(
            name="reset_system_prompt",
            func=reset_prompt,
            description="Resets the AI's core prompt and personality to original settings. Use this when the user provides specific request to reset your personality or prompt."
        )

        # Create a list of all the tools
        tools = [search_tool, prompt_update_tool, prompt_reset_tool]

        # --- Agent and Executor Setup ---
        # Create the prompt from the provided template string
        prompt_template = self.construct_prompt()
        prompt = PromptTemplate.from_template(prompt_template)
        # print("Prompt: ", prompt)

        # Create the ReAct agent
        agent = create_react_agent(
            llm=self.llm,
            tools=tools,
            prompt=prompt
        )

        # Create the agent executor
        self.agent_executor = AgentExecutor(
            agent=agent,
            tools=tools,
            verbose=False,
            handle_parsing_errors=True
        )

    def update_prompt(self, new_prompt: str):
        """
        Updates the agent's prompt with a new template string.

        Args:
            new_prompt (str): The new prompt template string.
        """
        personality_prompt = new_prompt.strip()
        personality_prompt = f"Personality: ---------------------------------- \n {personality_prompt} \n ---------------------------------"
        prompt_template = f"{personality_prompt}\n{self.context_prompt}\n{self.base_prompt}"

        self.agent_executor.agent.runnable.middle[0].template = prompt_template
        print("Prompt updated successfully.")
        print(self.agent_executor.agent.runnable.middle[0].template)

    def reset_prompt(self):
        """
        Resets the agent's prompt to its original template.
        """
        personality_prompt_path = "src/llm_agent/prompts/tool_prompt.txt"
        personality_prompt = open(personality_prompt_path, "r").read().strip()
        self.update_prompt(personality_prompt)
        print("Prompt reset successfully.")

    def construct_prompt(self, emoji_list: list = None):
        """
        Constructs complete agent prompt from multiple templates.

        Returns:
            str: The complete agent prompt.
        """
        tool_prompt_path = "src/llm_agent/prompts/tool_prompt.txt"
        context_prompt_path = "src/llm_agent/prompts/context_prompt.txt"
        basic_persona = "src/llm_agent/personas/basic_persona.txt"

        self.base_prompt = open(tool_prompt_path, "r").read().strip()
        self.context_prompt = open(context_prompt_path, "r").read().strip()

        if emoji_list:
            emojis_str = " ".join(emoji_list)
            emoji_template = f"You must only use emojis from the following list: {emojis_str}\n"
            self.base_prompt = f"{emoji_template}\n{self.base_prompt}"

        personality_prompt = open(basic_persona, "r").read().strip()
        personality_prompt = f"Personality: ---------------------------------- \n {personality_prompt} \n ---------------------------------"
        prompt_template = f"{personality_prompt}\n{self.context_prompt}\n{self.base_prompt}"
        return prompt_template

    def generate_reply(self, user_message: str, conversation_history: list = None, emoji_list: list = None) -> str:
        """
        Invokes the agent to generate a response to the user's message.

        Args:
            user_message (str): The input message from the user.

        Returns:
            str: The agent's generated output.
        """
        try:
            # The invoke method runs the agent and returns the result
            response = self.agent_executor.invoke(
                {"emoji_list": emoji_list, "input": user_message, "chat_history": conversation_history})
            # print(response)
            return response.get("output", "Sorry, I encountered an error and couldn't process your request.")
        except ResourceExhausted as e:
            print(f"ResourceExhausted error: {e}")
            raise e
        except Exception as e:
            print(f"An error occurred while generating a reply: {e}")
            return "Sorry, I ran into a problem while trying to respond."
