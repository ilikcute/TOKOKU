import os
import re
import sys
import subprocess
import csv
import io
from datetime import datetime

if getattr(sys, "frozen", False):
    PROJECT_ROOT = os.path.dirname(os.path.abspath(sys.executable))
else:
    PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TASK_NAME = "TOKOKU_Database_AutoBackup"
INTEGRITY_TASK_NAME = "TOKOKU_IntegrityCheck_Daily"
INTEGRITY_TASK_TIME = "06:30"
VALID_FREQUENCIES = {"DAILY", "WEEKLY", "MONTHLY", "HOURLY", "MINUTE", "ONCE"}
VALID_RUN_LEVELS = {"LIMITED", "HIGHEST"}


def _normalize_hhmm(time_str: str, fallback: str = "23:00") -> str:
    """Validasi dan normalkan format waktu HH:MM 24 jam."""
    try:
        return datetime.strptime(str(time_str or "").strip(), "%H:%M").strftime("%H:%M")
    except ValueError:
        return fallback

def get_python_exe_path() -> str:
    """Mengembalikan absolute path python.exe aktif di environment ini."""
    return sys.executable

def get_runner_script_path() -> str:
    """Mengembalikan absolute path runner script."""
    return os.path.join(PROJECT_ROOT, "tools", "scheduled_backup_runner.py")

def get_integrity_runner_script_path() -> str:
    """Mengembalikan absolute path runner script integrity check harian."""
    return os.path.join(PROJECT_ROOT, "tools", "integrity_checker.py")

def build_schtasks_command(
    task_name: str = TASK_NAME,
    frequency: str = "DAILY",
    time_str: str = "23:00",
    python_path: str = None,
    script_path: str = None,
    run_level: str = "LIMITED",
    user_account: str = None,
    extra_args: str = ""
) -> dict:
    """
    Menghasilkan daftar argumen CLI persis untuk `schtasks.exe` tanpa langsung mengeksekusinya.
    Memungkinkan review transparan sebelum dieksekusi ke OS.
    """
    py_exe = str(python_path or get_python_exe_path()).strip()
    runner = str(script_path or get_runner_script_path()).strip()
    clean_task = str(task_name or "").strip()
    if not re.match(r"^[A-Za-z0-9_.-]{1,128}$", clean_task):
        raise ValueError(f"Nama task scheduler tidak valid: '{task_name}'")
    for label, val in (("python_path", py_exe), ("script_path", runner)):
        if any(c in val for c in ('"', "\r", "\n")):
            raise ValueError(f"Path {label} mengandung karakter tidak valid.")
    clean_extra = str(extra_args or "").strip()
    if any(c in clean_extra for c in ('"', "\r", "\n", ";", "&", "|", ">", "<")):
        raise ValueError("Argumen tambahan task scheduler mengandung karakter berbahaya.")
    clean_user = str(user_account).strip() if user_account else None
    if clean_user and any(c in clean_user for c in ('"', "\r", "\n", "/")):
        raise ValueError("Nama akun Windows task scheduler tidak valid.")
    clean_time = _normalize_hhmm(time_str, fallback="23:00")
    clean_freq = str(frequency or "DAILY").strip().upper()
    if clean_freq not in VALID_FREQUENCIES:
        clean_freq = "DAILY"
    clean_level = str(run_level or "LIMITED").strip().upper()
    if clean_level not in VALID_RUN_LEVELS:
        clean_level = "LIMITED"

    # Action command: python "path_to_runner.py" [extra_args], or EXE --backup-run / --integrity-run when frozen
    is_frozen = (
        getattr(sys, "frozen", False)
        and (python_path is None or os.path.abspath(py_exe) == os.path.abspath(sys.executable))
    ) or os.path.basename(py_exe).lower() in ("tokoku_pos.exe", "tokoku.exe")
    if is_frozen:
        is_integrity = (clean_task == INTEGRITY_TASK_NAME) or ("integrity_checker" in runner.lower())
        cli_flag = "--integrity-run" if is_integrity else "--backup-run"
        action_str = f'"{py_exe}" {cli_flag}'
    else:
        action_str = f'"{py_exe}" "{runner}"'
    if clean_extra:
        action_str = f"{action_str} {clean_extra}"

    cli_args = [
        "schtasks",
        "/Create",
        "/F",                  # Force overwrite if exists
        "/TN", clean_task,     # Task Name
        "/TR", action_str,     # Task Run action
        "/SC", clean_freq,     # Schedule: DAILY, WEEKLY, HOURLY, MINUTE
        "/ST", clean_time,     # Start Time: 23:00
        "/RL", clean_level     # Run Level: LIMITED (default) / HIGHEST
    ]

    if clean_user:
        cli_args.extend(["/RU", clean_user])

    cmd_string = subprocess.list2cmdline(cli_args)

    return {
        "task_name": clean_task,
        "frequency": clean_freq,
        "time": clean_time,
        "python_exe": py_exe,
        "runner_script": runner,
        "run_level": clean_level,
        "user_account": clean_user,
        "cli_args": cli_args,
        "command_string": cmd_string
    }

def get_scheduler_status(task_name: str = TASK_NAME) -> dict:
    """
    Mengecek status task di Windows Task Scheduler menggunakan `schtasks /Query`.
    """
    cmd = ["schtasks", "/Query", "/TN", task_name, "/FO", "CSV", "/V"]
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            shell=False,
            timeout=15,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        if proc.returncode != 0:
            return {
                "exists": False,
                "status": "NOT_REGISTERED",
                "message": f"Task '{task_name}' belum terdaftar di Windows Task Scheduler."
            }

        # Parse CSV output
        reader = csv.DictReader(io.StringIO(proc.stdout))
        row = next(reader, None)
        if not row:
            return {
                "exists": True,
                "status": "REGISTERED",
                "raw_output": proc.stdout
            }

        status = row.get("Status") or row.get("Scheduled Task State") or "READY"
        next_run = row.get("Next Run Time") or "-"
        last_run = row.get("Last Run Time") or "-"
        last_result = row.get("Last Result") or "-"
        run_as = row.get("Run As User") or "-"
        logon_mode = row.get("Logon Mode") or "-"

        return {
            "exists": True,
            "task_name": task_name,
            "status": status,
            "next_run_time": next_run,
            "last_run_time": last_run,
            "last_result": last_result,
            "author": row.get("Author", "-"),
            "run_as_user": run_as,
            "logon_mode": logon_mode,
            "task_to_run": row.get("Task To Run", "-")
        }
    except Exception as e:
        return {
            "exists": False,
            "status": "ERROR",
            "message": f"Gagal mengecek Task Scheduler: {e}"
        }

def register_scheduled_task(
    task_name: str = TASK_NAME,
    frequency: str = "DAILY",
    time_str: str = "23:00",
    python_path: str = None,
    script_path: str = None,
    run_level: str = "LIMITED",
    user_account: str = None,
    extra_args: str = ""
) -> dict:
    """
    Mendaftarkan atau memperbarui Task di Windows Task Scheduler.
    Default run_level adalah 'LIMITED' agar dapat dijalankan tanpa elevasi UAC Administrator.
    """
    cmd_info = build_schtasks_command(
        task_name=task_name,
        frequency=frequency,
        time_str=time_str,
        python_path=python_path,
        script_path=script_path,
        run_level=run_level,
        user_account=user_account,
        extra_args=extra_args
    )

    try:
        proc = subprocess.run(
            cmd_info["cli_args"],
            capture_output=True,
            text=True,
            shell=False,
            timeout=15,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )

        if proc.returncode != 0:
            err_msg = proc.stderr or proc.stdout
            # Fallback otomatis jika HIGHEST gagal karena access denied
            if run_level == "HIGHEST" and ("access is denied" in err_msg.lower() or "denied" in err_msg.lower()):
                fallback_info = build_schtasks_command(
                    task_name=task_name,
                    frequency=frequency,
                    time_str=time_str,
                    python_path=python_path,
                    script_path=script_path,
                    run_level="LIMITED",
                    user_account=user_account,
                    extra_args=extra_args
                )
                proc_fb = subprocess.run(
                    fallback_info["cli_args"],
                    capture_output=True,
                    text=True,
                    shell=False,
                    timeout=15,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
                if proc_fb.returncode == 0:
                    return {
                        "status": "SUCCESS",
                        "message": proc_fb.stdout.strip(),
                        "task_info": get_scheduler_status(task_name),
                        "command": fallback_info["command_string"]
                    }

            return {
                "status": "FAILED",
                "error": err_msg.strip(),
                "command": cmd_info["command_string"]
            }

        return {
            "status": "SUCCESS",
            "message": proc.stdout.strip(),
            "task_info": get_scheduler_status(task_name),
            "command": cmd_info["command_string"]
        }
    except Exception as e:
        return {
            "status": "FAILED",
            "error": str(e),
            "command": cmd_info["command_string"]
        }

def register_integrity_scheduled_task(
    time_str: str = INTEGRITY_TASK_TIME,
    python_path: str = None,
    notify: bool = True,
    run_level: str = "LIMITED",
    user_account: str = None
) -> dict:
    """
    Mendaftarkan Task Harian untuk menjalankan invariant check
    (TOKOKU_IntegrityCheck_Daily) via Task Scheduler.
    """
    return register_scheduled_task(
        task_name=INTEGRITY_TASK_NAME,
        frequency="DAILY",
        time_str=_normalize_hhmm(time_str, fallback=INTEGRITY_TASK_TIME),
        python_path=python_path,
        script_path=get_integrity_runner_script_path(),
        run_level=run_level,
        user_account=user_account,
        extra_args="--notify" if notify else "",
    )

def delete_scheduled_task(task_name: str = TASK_NAME) -> dict:
    """
    Menghapus Task dari Windows Task Scheduler.
    """
    cmd = ["schtasks", "/Delete", "/TN", task_name, "/F"]
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            shell=False,
            timeout=15,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        if proc.returncode != 0:
            return {
                "status": "FAILED",
                "error": proc.stderr or proc.stdout
            }
        return {
            "status": "SUCCESS",
            "message": proc.stdout.strip()
        }
    except Exception as e:
        return {
            "status": "FAILED",
            "error": str(e)
        }

def run_scheduled_task_now(task_name: str = TASK_NAME) -> dict:
    """
    Memicu eksekusi langsung task di Task Scheduler via `schtasks /Run`.
    """
    cmd = ["schtasks", "/Run", "/TN", task_name]
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            shell=False,
            timeout=15,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        if proc.returncode != 0:
            return {
                "status": "FAILED",
                "error": proc.stderr or proc.stdout
            }
        return {
            "status": "SUCCESS",
            "message": proc.stdout.strip()
        }
    except Exception as e:
        return {
            "status": "FAILED",
            "error": str(e)
        }
