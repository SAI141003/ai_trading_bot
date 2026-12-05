import schedule
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parent

TRADE_TIME = "09:20"
EXIT_TIME = "15:15"


def run_script(script_name):
    script_path = PROJECT_ROOT / script_name
    print(f"\nRunning {script_name} at {datetime.now().strftime('%H:%M:%S')}...")
    subprocess.run(
        [sys.executable, str(script_path)],
        cwd=PROJECT_ROOT,
        check=True,
    )


def run_main_trade():
    run_script("main.py")


def run_exit_logger():
    run_script("exit_trades.py")


def main():
    schedule.every().day.at(TRADE_TIME).do(run_main_trade)
    schedule.every().day.at(EXIT_TIME).do(run_exit_logger)
    print("Auto Scheduler Started")
    print(f"Will run main.py at {TRADE_TIME} and exit_trades.py at {EXIT_TIME} each day.")

    while True:
        schedule.run_pending()
        time.sleep(30)


if __name__ == "__main__":
    main()

