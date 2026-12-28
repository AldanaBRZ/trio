# Safety: what Trio protects and what it does not

- **Each step of an AI has a /tmp of its own**, also /var/tmp and /dev/shm. It is empty at first and gone
  afterwards, so studies that work beside each other cannot change each other's scratch files. If a sandbox
  does not work inside another one on your system, only the usual scratch folder is a separate one.
- **An experiment gets selected settings from your terminal**, including search paths and
  settings for Python and the graphics card. Its `run.json` holds the paths. If Trio cannot
  check whether the graphics card is free, it says so.
- **The approval shows the estimate and when Trio ends the test.** Trio allows 2 minutes
  beyond a stated maximum. For an estimate it allows twice that long, at least 10 minutes.
  The limit in the study settings still applies. A first look always ends within 62 minutes,
  including the 2 minutes to finish. What it saved is kept.
- **The AIs' shell commands run in each tool's own sandbox**, set to write only to their copy of
  the study. The sandboxes come from the tools; Trio only switches them on. The AIs **can read
  other files on your computer**, and they can use the web. Do not run Trio where there is
  something they must not see.
- **Experiments run in a protected area**, once you approve them. They can use the graphics card,
  write only to their own folders, and have no internet unless the text you approve asks for it. Of
  your home folder they see only models, tools, Python environments and `reference/`. This keeps out
  mistakes, but it is not a wall against a determined attacker. Each try has its own output folder.
  If the program supervising the test dies, the protected area shuts down with it. Trio waits
  for the old try to let go of its locks and ignores unfinished results. **Start it anyway**
  applies only to that try. The AIs are told what the protected area does, and do not hold a round back for a fault that this rules
  out. Read the script first. With `run = "auto"` in the config they run without asking you, after the audit.
- **Agreement between three AIs is not proof.** They can share the same mistake. Read the
  evidence yourself before you rely on a claim or publish it.
- **The page listens on 127.0.0.1 only** and needs a one-time link and a key that is kept in
  memory. It has not been reviewed by a security expert.
- Instructions hidden in a web page or a file can mislead an AI. The audit may not notice.
- **Keys.** Trio passes only listed environment variables to the tools. The AIs get their own
  configuration paths and the system proxy, which can include a password. Experiments and local
  media programs get neither. Also check saved
  credentials and paid overage settings in the providers' own tools. Environment filtering alone cannot enforce a
  billing ceiling.
