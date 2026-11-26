import argparse, csv, glob, os, statistics, sys
import yaml
from tensorboard.backend.event_processing.event_accumulator import EventAccumulator

# Run in terminal: python make_row.py results/<run_id> [results/<run_id> ...]
# (e.g. python make_row.py results/mixed1_seed1 results/mixed1_seed2)

COLUMNS = ["training_process_id","random_seed","reward_type","goal_reward","step_penalty",
"checkpoint_bonus","learning_algorithm","learning_rate","batch_size","hidden_units",
"number_layers","training_steps","training_stability","average_steps_to_escape",
"steps_to_threshold","final_success_rate","buffer_size","config_id","environment_version",
"num_agents","num_environments","reached_threshold","average_episode_length","final_entropy"] #csv file columns

def param_value(v):
    if isinstance(v, (int, float)):
        return v
    if isinstance(v, dict):
        if "value" in v and isinstance(v["value"], (int, float)):
            return v["value"]
        for sub in v.values():
            r = param_value(sub)
            if r is not None:
                return r
    if isinstance(v, list):
        for sub in v:
            r = param_value(sub)
            if r is not None:
                return r
    return None

def series(ea, tag):
    if tag not in ea.Tags()["scalars"]:
        return []
    return [(e.step, e.value) for e in ea.Scalars(tag)]

def mean(xs):
    return round(statistics.mean(xs), 4) if xs else ""

def build_row(run_dir, a):
    cfg = yaml.safe_load(open(os.path.join(run_dir, "configuration.yaml")))
    beh = next(iter(cfg["behaviors"].values()))
    hp, net = beh["hyperparameters"], beh["network_settings"]
    envp = cfg.get("environment_parameters") or {}
    run_id = cfg.get("checkpoint_settings", {}).get("run_id") or os.path.basename(run_dir.rstrip("/"))
    rtype = param_value(envp.get("reward_type"))
    ev = glob.glob(os.path.join(run_dir, "**", "events.out.tfevents*"), recursive=True)
    if not ev:
        sys.exit(f"No TensorBoard events in {run_dir}")
    ea = EventAccumulator(os.path.dirname(ev[0])); ea.Reload()
    succ = series(ea, "Custom/Success")
    vals = [v for _, v in succ]
    w = vals[-a.window:]
    steps_to_thr, reached = "", False
    for i in range(len(vals)):
        smooth = statistics.mean(vals[max(0, i - a.smooth + 1): i + 1])
        if smooth >= a.threshold:
            steps_to_thr, reached = succ[i][0], True
            break
    esc = [v for _, v in series(ea, "Custom/StepsToEscape")][-a.window:]
    eplen = [v for _, v in series(ea, "Environment/Episode Length")][-a.window:]
    ent = series(ea, "Policy/Entropy")
    return {
        "training_process_id": run_id,
        "random_seed": cfg.get("env_settings", {}).get("seed", ""),
        "reward_type": "" if rtype is None else ("shaped" if rtype > 0.5 else "sparse"),
        "goal_reward": param_value(envp.get("goal_reward")),
        "step_penalty": param_value(envp.get("step_penalty")),
        "checkpoint_bonus": param_value(envp.get("checkpoint_bonus")),
        "learning_algorithm": beh.get("trainer_type"),
        "learning_rate": hp.get("learning_rate"),
        "batch_size": hp.get("batch_size"),
        "hidden_units": net.get("hidden_units"),
        "number_layers": net.get("num_layers"),
        "training_steps": beh.get("max_steps"),
        "training_stability": round(statistics.pstdev(w), 4) if len(w) > 1 else "",
        "average_steps_to_escape": mean(esc),
        "steps_to_threshold": steps_to_thr,
        "final_success_rate": mean(w),
        "buffer_size": hp.get("buffer_size"),
        "config_id": run_id.split("_seed")[0],
        "environment_version": a.env_version,
        "num_agents": 3,
        "num_environments": cfg.get("env_settings", {}).get("num_envs", 1),
        "reached_threshold": str(reached).lower(),
        "average_episode_length": mean(eplen),
        "final_entropy": round(ent[-1][1], 4) if ent else "",
    }

p = argparse.ArgumentParser()
p.add_argument("runs", nargs="+")
p.add_argument("--out", default="my_rows.csv")
p.add_argument("--threshold", type=float, default=0.8)
p.add_argument("--smooth", type=int, default=3)
p.add_argument("--window", type=int, default=5)
p.add_argument("--env-version", default="Dungeon Escape v1")
a = p.parse_args()
rows = [build_row(r, a) for r in a.runs]
with open(a.out, "w", newline="") as f:
    wr = csv.DictWriter(f, fieldnames=COLUMNS); wr.writeheader(); wr.writerows(rows)
for r in rows:
    print("\n".join(f"{c:>24}: {r[c]}" for c in COLUMNS)); print()
print(f"Saved {len(rows)} row(s) to {a.out}  (threshold={a.threshold}, smooth={a.smooth}, window={a.window})")
