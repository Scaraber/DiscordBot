import os
from typing import Dict, List, Optional
import yaml


class PersonalityHandler:
    """
    Manages AI personalities stored as text files in a directory.

    - Loads personalities from a specified folder.
    - Allows retrieving personality names.
    - Allows retrieving a personality's content by its name.
    - Allows retrieving all personalities.
    - Allows saving a new personality or updating an existing one.
    - Allows deleting a personality.
    """

    def __init__(self):
        """
        Initializes the personality handler.

        Args:
            personalities_dir (str, optional): The directory where personality files are stored.
                                               If None, it defaults to a 'personas' directory
                                               at the same level as the 'ai_agent' directory.
        """
        self.config_path = "src_2/ai_agent/config.yaml"
        self.config = None
        try:
            with open(self.config_path, 'r', encoding='utf-8') as f:
                self.config = yaml.safe_load(f)
        except Exception as e:
            print(f"An unexpected error occurred: {e}")
        active_persona_id = self.config['agent_config']['current_persona_id']
        personalities_dir = self.config['personas']
        print(personalities_dir)

        # if personalities_dir:
        #     self.personalities_dir = personalities_dir
        # else:
        #     # Assume the structure is src_2/ai_agent and src_2/personas
        #     script_dir = os.path.dirname(os.path.abspath(__file__))
        #     self.personalities_dir = os.path.abspath(
        #         os.path.join(script_dir, '..', 'personas'))

        # if not os.path.isdir(self.personalities_dir):
        #     try:
        #         os.makedirs(self.personalities_dir)
        #     except OSError as e:
        #         # Handle potential race condition if another process creates the directory
        #         if not os.path.isdir(self.personalities_dir):
        #             raise e

    def get_personality_names(self) -> List[str]:
        """
        Gets a list of all available personality names.

        Returns:
            list[str]: A list of personality names (filenames without extension).
        """
        names = []
        try:
            for filename in os.listdir(self.personalities_dir):
                if filename.endswith(".txt"):
                    names.append(os.path.splitext(filename)[0])
        except FileNotFoundError:
            return []
        return sorted(names)

    def get_personality(self, name: str) -> Optional[Dict[str, str]]:
        """
        Gets the details of a specific personality by name.

        The comment "info in json format" is interpreted as returning a
        dictionary that can be easily serialized to JSON.

        Args:
            name (str): The name of the personality (the filename without extension).

        Returns:
            dict | None: A dictionary with 'name' and 'description' if found, otherwise None.
        """
        filepath = os.path.join(self.personalities_dir, f"{name}.txt")
        if not os.path.isfile(filepath):
            return None

        try:
            with open(filepath, 'r', encoding='utf-8') as f:
                content = f.read()
            return {"name": name, "description": content}
        except IOError:
            return None

    def get_all_personalities(self) -> List[Dict[str, str]]:
        """
        Gets a list of all personalities with their details.

        Returns:
            list[dict]: A list of personality dictionaries.
        """
        return [p for p in (self.get_personality(name) for name in self.get_personality_names()) if p]

    def save_personality(self, name: str, description: str) -> bool:
        """
        Saves a new personality or updates an existing one.

        Args:
            name (str): The name for the personality file.
            description (str): The content/description of the personality.

        Returns:
            bool: True on success, False on failure.
        """
        if not name or not isinstance(name, str) or any(c in name for c in ('..', '/', '\\')):
            return False

        filepath = os.path.join(self.personalities_dir, f"{name}.txt")
        try:
            with open(filepath, 'w', encoding='utf-8') as f:
                f.write(description)
            return True
        except IOError:
            return False
