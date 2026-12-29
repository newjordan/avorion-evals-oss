# Omnispace native evaluation mod

Install identical copies on the dedicated server and test client. The mod
changes save data. Use a disposable galaxy with no other players.

The command script provides the local console operations used by the runner.
The five supporting scripts track episode timing, craft ownership, the HUD
marker and heartbeat, client input transitions and server effects. Bootstrap
creates a test ship or resets a marked fixture with crew and equipment before
the trial. It leaves other entities in place. Use an empty sector for control
runs. The operator must seal a stopped source and launch a new clone for each
trial. See docs/native.md in the source distribution.
