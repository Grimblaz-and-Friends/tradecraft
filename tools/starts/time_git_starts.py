"""TEMPORARY (#1021 E4a): time git starts with no tracing, trace2 to a folder and the performance trace to a file."""
import os
import statistics
import subprocess
import sys
import tempfile
import time

STARTS, ROUNDS = 200, 7
base = {k: v for k, v in os.environ.items() if not k.upper().startswith("GIT_TRACE")}
root = tempfile.mkdtemp(prefix="time-git-")
repo = os.path.join(root, "repo")
subprocess.run(["git", "init", "-q", repo], stdin=subprocess.DEVNULL, capture_output=True, check=True)
with open(os.path.join(repo, "a.txt"), "w") as handle:
    handle.write("a\n")
subprocess.run(["git", "-C", repo, "add", "a.txt"], stdin=subprocess.DEVNULL, capture_output=True, check=True)
subprocess.run(["git", "-C", repo, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "a"], stdin=subprocess.DEVNULL, capture_output=True, check=True)


def arm_env(arm, round_number):
    env = dict(base)
    if arm == "trace2":
        folder = os.path.join(root, f"t2-{round_number}")
        os.makedirs(folder, exist_ok=True)
        env["GIT_TRACE2_EVENT"] = folder
    elif arm == "performance":
        env["GIT_TRACE_PERFORMANCE"] = os.path.join(root, f"perf-{round_number}.txt")
    return env


arms = ["none", "trace2", "performance"]
times = {arm: [] for arm in arms}
for round_number in range(ROUNDS):
    order = arms[round_number % 3:] + arms[:round_number % 3]
    for arm in order:
        env = arm_env(arm, round_number)
        began = time.perf_counter()
        for _ in range(STARTS):
            subprocess.run(["git", "status"], cwd=repo, env=env, stdin=subprocess.DEVNULL,
                           capture_output=True, check=True)
        times[arm].append((time.perf_counter() - began) * 1000 / STARTS)
print(f"platform {sys.platform}; {subprocess.run(['git', '--version'], stdin=subprocess.DEVNULL, capture_output=True, text=True).stdout.strip()}")
print(f"{STARTS} starts a round, {ROUNDS} rounds, arms rotating")
medians = {arm: statistics.median(times[arm]) for arm in arms}
for arm in arms:
    print(f"{arm:12} smallest {min(times[arm]):7.2f} ms  median {medians[arm]:7.2f} ms  rounds "
          + " ".join(f"{t:.2f}" for t in times[arm]))
added_t2 = medians["trace2"] - medians["none"]
added_perf = medians["performance"] - medians["none"]
print(f"added by trace2 {added_t2:.2f} ms, by performance {added_perf:.2f} ms,"
      f" ratio {added_perf / added_t2 if added_t2 else float('nan'):.3f}")
