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

    def __init__(self, model_name: str, system_prompt: str, google_api_key: str, tools: list):
        """
        Initializes the agent.

        Args:
            model_name (str): The name of the Google Generative AI model to use (e.g., "gemini-1.5-flash").
            system_prompt (str): The initial prompt for the agent.
            google_api_key (str): The API key for Google Generative AI.
            tools (list): A list of tools to be used by the agent.

        """
        # Load environment variables from a .env file
        load_dotenv()

        # --- API Key and Environment Setup ---
        tavily_api_key = os.getenv("TAVILY_API_KEY")
        langsmith_api_key = os.getenv("LANGSMITH_API_KEY")

        if langsmith_api_key:
            os.environ["LANGCHAIN_TRACING_V2"] = "true"
            os.environ["LANGCHAIN_API_KEY"] = langsmith_api_key

        # --- LLM and Tool Initialization ---
        # Initialize the language model
        self.llm = ChatGoogleGenerativeAI(
            model=model_name,
            google_api_key=google_api_key,
            temperature=0.1
        )

        # Create the ReAct agent
        agent = create_react_agent(
            llm=self.llm,
            tools=tools,
            prompt=system_prompt
        )

        # Create the agent executor
        self.agent_executor = AgentExecutor(
            agent=agent,
            tools=tools,
            verbose=False,
            handle_parsing_errors=True
        )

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

            return response.get("output", "Sorry, I encountered an error and couldn't process your request.")
        except ResourceExhausted as e:
            print(f"ResourceExhausted error: {e}")
            raise e
        except Exception as e:
            print(f"An error occurred while generating a reply: {e}")
            return "Sorry, I ran into a problem while trying to respond."
