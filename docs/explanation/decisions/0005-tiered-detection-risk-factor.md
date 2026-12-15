# 0005. Investigate players in three levels of depth, driven by a risk factor

Date: 2026-02-24 (project start) · Status: accepted · Deciders: Thierry Bungaroo and team

## Context and problem
Analysing every player in full detail, on every match, is too expensive. If VigilanSee were ever in the position of replacing a game's anti-cheat, running the deepest analysis on everyone would not be affordable at our scale. We needed a way to spend analysis where it matters: on the players most likely to be cheating.

## Summary
Full-depth analysis on everyone costs too much; we chose three levels of investigation, light for everyone and deeper only as a player's risk factor rises, with machine learning helping to set that risk factor rather than deciding alone.

## Options considered
- **Full-depth analysis on every player.** The most thorough, and not affordable at our scale.
- **Three levels of depth, driven by a risk factor.**
  - Light overview, for everyone: statistical anomalies such as a very high headshot rate followed by a drastic drop (as if someone noticed their accuracy was suspicious and toned the cheat down). Small variations don't count; only drastic changes do.
  - Mid level, when the risk factor gets high: more resources and more algorithms on the specific plays that look suspicious. For example: did that push make sense, did he check the corners, does he usually check them compared to his own habits, did he act only on information he could have had at that moment (what he could see and hear, the map, his weapon)? On B site on Dust 2, a terrorist sees a CT in the corridor and a smoke pops: does his pre-fire aim where he last saw the CT, or between the CT and a safe spot?
  - Maximum level, when it gets higher still: tick-by-tick investigation of every situation, with every algorithm relevant to the case. How he walks and paths, what information he had at every moment, and whether everything leading up to each kill makes sense.
- **Letting machine learning decide who is cheating on its own.** Never intended: the ML is a tool, not the judge.

## Decision and why
Three levels, with the risk factor deciding which level a player is in. The risk factor is a score from 0 to 100 that moves up and down over time. 100 would mean certainty, which we never claim. An average player should sit around 20 to 30; around 50 to 60 a player moves to the mid level; above 60 the maximum level applies. These thresholds are a starting point, not calibrated values, and how the score is calculated is still open.

Machine learning pre-allocates the risk factor from previous patterns, including ones human eyes can't see, instead of starting everyone at the lowest level. After a few games it can raise or lower a player's risk factor.

## Consequences accepted
- A cheater who stays under the thresholds only gets the light analysis. How well the thresholds catch cheaters has to be measured and calibrated.
- The risk factor's calculation and thresholds are not settled yet.
- For the Greenlight, we temporarily shortcut this design: we run the tick-level analysis on everyone, and the ML carries most of the work, to validate the approach. The algorithm-based levels come once the whole pipeline works.
