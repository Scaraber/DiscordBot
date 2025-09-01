# Discord AI Bot

This is a simple Discord bot that connects to a LangChain AI agent. It lets you talk to the agent in a Discord server, and it can use tools like web search to answer questions. It has ability to change personalities on the run, and supports using multiple LLM resources seamlessly.

Work still in progress.



How to Get it Running

# Create the environment

### 1. Make a Virtual Environment

```
python -m venv bot-env
```

Then, turn it on.

Windows:

```
.\bot-env\Scripts\activate
```

macOS / Linux:

```
source bot-env/bin/activate
```

### 2. Install the required libraries.

Run this command to install all the libraries the bot needs from requirements.txt.

```
pip install -r requirements.txt
```

### 3. Add Your API Keys

You'll need to get API keys for Discord, Google, and Tavily.

Create a file named .env in the main folder.

Copy the text below into it and paste your keys.

# Enviroment Variables

Set up API keys for Discord, Google, and Tavily in the .env file.

GOOGLE_API_KEYS and GEMINI_MODEL_IDS support multiple values.

Multiple values in .env can be separated by a comma ','.

```
GOOGLE_API_KEYS='your_google_api_key_1,your_google_api_key_2'
LANGSMITH_API_KEY='your_langsmith_api_key'
TAVILY_API_KEY='your_tavily_api_key'
DISCORD_TOKEN='your_discord_token'

GEMINI_MODEL_IDS='your_model_name_1,your_model_name_2'
```

# Start the Bot

Run this command from the main project folder.

```
py src_2\main.py
```
