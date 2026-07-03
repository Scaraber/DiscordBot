from .port import KernelEvent, KernelPort, KernelSession

__all__ = ["KernelEvent", "KernelPort", "KernelSession", "build_kernel"]


def build_kernel(cfg) -> KernelPort:
    """Factory: pick the kernel adapter from config (ARCHITECTURE.md §0)."""
    if cfg.kernel.adapter == "mock":
        from .mock_adapter import MockKernel
        return MockKernel()
    if cfg.kernel.adapter == "opencode":
        from .opencode_adapter import OpencodeKernel
        return OpencodeKernel(cfg)
    from .claude_agent_sdk_adapter import ClaudeAgentSdkKernel
    return ClaudeAgentSdkKernel(cfg)
