import subprocess


def run_report(name):
    subprocess.check_output(f"cat reports/{name}", shell=True)
