
import sys
import sqlite3

import telegram
import httpx

from telegram.ext import JobQueue
from engibot import __version__


def main():
    """Punto de entrada principal de EngiBot."""

    print("=" * 60)
    print("                      ENGIBOT")
    print("          Engineering Opportunity Bot")
    print("=" * 60)

    print(f"EngiBot:  {__version__}")
    print(f"Python:   {sys.version.split()[0]}")
    print(f"Telegram: {telegram.__version__}")
    print(f"HTTPX:    {httpx.__version__}")
    print(f"SQLite:   {sqlite3.sqlite_version}")

    # Comprobar el planificador de tareas
    JobQueue()

    print("-" * 60)
    print("Dependencias verificadas correctamente.")
    print("EngiBot preparado para iniciar el desarrollo.")
    print("=" * 60)


if __name__ == "__main__":
    main()
