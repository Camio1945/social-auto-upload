from __future__ import annotations

import shlex
import subprocess


def run_command(command: list[str]) -> None:
    print("Running:", " ".join(shlex.quote(part) for part in command))
    subprocess.run(command, check=True)


def build_commands(account: str) -> list[list[str]]:
    # account_name is user-defined. One account_name maps to one account file.
    # You can prepare multiple account names and run them in parallel.
    return [
        ["sau", "xiaohongshu", "login", "--account", account, "--headless"],
        ["sau", "xiaohongshu", "check", "--account", account],
        [
            "sau",
            "xiaohongshu",
            "upload-video",
            "--account",
            account,
            "--file",
            "videos/demo.mp4",
            "--title",
            "Xiaohongshu video from Python",
            "--desc",
            "Xiaohongshu video description from Python",
            "--tags",
            "cli,video",
            "--thumbnail",
            "videos/demo.png",
            "--headless",
        ],
        [
            "sau",
            "xiaohongshu",
            "upload-note",
            "--account",
            account,
            "--images",
            "videos/1.png",
            "videos/2.png",
            "--title",
            "Xiaohongshu note title from Python",
            "--note",
            "Xiaohongshu note from Python",
            "--tags",
            "cli,note",
            "--headless",
        ],
    ]


def main() -> None:
    account = "account_a"
    for command in build_commands(account):
        run_command(command)


if __name__ == "__main__":
    main()
