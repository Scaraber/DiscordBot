import os
from dotenv import load_dotenv

from ai_agent.agent import Agent
from ai_agent.personality_handler import PersonalityHandler


class AgentHandler:
    def __init__(self):
        self.google_api_keys = self._load_list_env_var("GOOGLE_API_KEYS")
        self.model_names = self._load_list_env_var("GEMINI_MODEL_IDS")
        self.personalities_path = "src_2\personas"
        self.personality_handler = PersonalityHandler(self.personalities_path)
        # print(self.personality_handler.get_personality_names())
        self.agent = None

    def _load_list_env_var(self, env_var_name):
        load_dotenv()
        keys_str = os.getenv(env_var_name)
        if not keys_str:
            raise ValueError(f"{env_var_name} must be set in the .env file.")
        return [key.strip() for key in keys_str.split(',')]

    def message_agent(self, message):
        if not self.agent:
            self.agent = Agent(self.google_api_keys, self.model_names)
        return self.agent.message(message)
