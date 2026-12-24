from .port import KernelPort


def build_kernel(cfg) -> KernelPort:
    """Factory: pick the kernel adapter from config."""
    if cfg.kernel.adapter == "mock":
        from .mock import MockKernel
        return MockKernel()
    from .claude import ClaudeAgentSdkKernel
    return ClaudeAgentSdkKernel(cfg)
