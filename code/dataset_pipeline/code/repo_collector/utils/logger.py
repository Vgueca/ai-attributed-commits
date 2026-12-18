"""Colored console logger shared by all collectors."""

from colorama import init, Fore, Style, Back

init(autoreset=True)


class ColoredLogger:
    """Static methods that print color-tagged status lines to stdout."""

    @staticmethod
    def info(message: str):
        print(f"{Fore.CYAN}[INFO]{Style.RESET_ALL} {message}")

    @staticmethod
    def success(message: str):
        print(f"{Fore.GREEN}[✓]{Style.RESET_ALL} {message}")

    @staticmethod
    def warning(message: str):
        print(f"{Fore.YELLOW}[!]{Style.RESET_ALL} {message}")

    @staticmethod
    def error(message: str):
        print(f"{Fore.RED}[✗]{Style.RESET_ALL} {message}")

    @staticmethod
    def step(message: str):
        print(f"{Fore.MAGENTA}[STEP]{Style.RESET_ALL} {message}")

    @staticmethod
    def progress(current: int, total: int, item_name: str = "items", show_percent: bool = True):
        """Single-line progress bar that updates in place."""
        percent = (current / total * 100) if total > 0 else 0
        bar_length = 30
        filled = int(bar_length * current / total) if total > 0 else 0
        bar = "█" * filled + "░" * (bar_length - filled)

        if show_percent:
            message = f"{Fore.CYAN}[{current}/{total}]{Style.RESET_ALL} {bar} {Fore.GREEN}{percent:.1f}%{Style.RESET_ALL} - {item_name}"
        else:
            message = f"{Fore.CYAN}[{current}/{total}]{Style.RESET_ALL} {bar} - {item_name}"
        print(f"\r{message}", end="", flush=True)
        if current == total:
            print()

    @staticmethod
    def header(message: str):
        print(f"\n{Back.BLUE}{Fore.WHITE}{Style.BRIGHT} {message} {Style.RESET_ALL}\n")

    @staticmethod
    def subheader(message: str):
        print(f"{Fore.BLUE}{Style.BRIGHT}→ {message}{Style.RESET_ALL}")
