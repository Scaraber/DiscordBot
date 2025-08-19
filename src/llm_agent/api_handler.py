import os
from dotenv import load_dotenv

from llm_agent.agent import Agent


class ApiHandler:
    def __init__(self):
        self.google_api_keys = self._load_list_env_var("GOOGLE_API_KEYS")
        self.model_names = self._load_list_env_var("GEMINI_MODEL_IDS")
        # 1. Configure the Agent's parameters
        self.current_key_index = 0
        self.current_model_index = 0

    def _load_list_env_var(self, env_var_name):
        load_dotenv()
        keys_str = os.getenv(env_var_name)
        if not keys_str:
            raise ValueError(f"{env_var_name} must be set in the .env file.")
        return [key.strip() for key in keys_str.split(',')]

    def get_next_agent(self, emoji_list: list = None):
        print("Getting next agent...")

        if self.current_key_index >= len(self.google_api_keys):
            return None

        try:
            llm_agent = Agent(
                model_name=self.model_names[self.current_model_index],
                google_api_key=self.google_api_keys[self.current_key_index],
                emoji_list=emoji_list
            )
            if self.current_model_index < len(self.model_names) - 1:
                self.current_model_index += 1
            else:
                self.current_model_index = 0
                if self.current_key_index < len(self.google_api_keys) - 1:
                    self.current_key_index += 1

            return llm_agent

        except Exception as e:
            print(f"Fatal Error: Failed to create the agent: {e}")
            return

    def reset_api_handler(self):
        self.current_key_index = 0
        self.current_model_index = 0
