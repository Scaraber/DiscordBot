from langchain.agents import Tool, AgentExecutor, create_react_agent
from langchain_tavily import TavilySearch
from .personality_handler import PersonalityHandler


class Tools():

    def __init__(self, personality_handler: PersonalityHandler):
        self.personality_handler = personality_handler

        # Initialize the search tool
        search = TavilySearch()
        search_tool = Tool(
            name="tavily_search",
            func=search.run,
            description="A powerful search engine for finding real-time information about current events, news, and people. Use this for any questions that require up-to-date information."
        )

        save_personality = self.personality_handler.save_personality
        save_personality_tool = Tool(
            name="save_personality",
            func=save_personality,
            desription="A Tool for saving personality that will modify Agent's behaviour. Use this when the user provides specific, detailed instructions on how to behave, what persona to adopt, or what rules to follow. The entire text of the new instructions should be passed as the argument. If user wants to modify existing personality, use the same name as an already exisitng personality. Otherwise use new name."
        )

        personality_list = self.personality_handler.get_all_personalities
        personality_list_tool = Tool(
            name="personality_list",
            func=personality_list,
            desription="A tool for reading existing personalities. Use this tool to see existing personality names and descriptions."
        )

        self.tools = [search_tool, save_personality_tool]

    def get_tools(self):
        return self.tools
