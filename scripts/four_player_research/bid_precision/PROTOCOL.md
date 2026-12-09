# Direct precision test of the full planner against the fixed cap

This narrow supplementary test was specified after the primary four-player bank and bid-mechanism bank closed. The bold bid-only planner improved focal win share in the primary bank. The smaller mechanism bank also favored the fixed late cap over Hard, and its FULL–CAP simultaneous interval spanned zero. The new bank asks whether the extra full-planner machinery improves over the cheap cap by a practically meaningful amount. It has one prespecified comparison and excludes all earlier observations from the estimate.

## Design

Play exactly 12,288 fresh matched four-player deals, two full games per deal. Both arms face three released Hard bots; the focal seat uses either unchanged FULL or unchanged CAP from the frozen bid-mechanism runtime. FULL uses the bold planner's signed bid and ordinary released policy elsewhere. CAP submits offered 24 on turns 4+ with actual released bid at least 30, cash of at least $50, and at least 30 stock tokens. All other decisions use released Hard. Pair both games on seed, focal seat, map and opening draw. All sealed choices are submitted against the same pre-reveal state. The policy can change subsequent positions and chance requests. Each of the 16 map/draw/focal-seat cells receives 768 deals.

Use the reserved Java seed domain [2^42,2^43). Apply an odd-multiplier bijection modulo 2^42 to the offset deal index, xor with itself right-shifted, then add 2^42. No deal repeats or overlaps the earlier studies. Validation worlds lie outside this namespace. The registry pins the exact previous BidArena classes, JVM classpath and model; no Java source is compiled or policy changed. Validate the frozen identity and reproduce previously archived FULL and CAP diagnostic digests before scientific work.

## Estimation and decision

The primary endpoint is focal terminal win share, splitting tied first place. Compute FULL minus CAP within each deal and average differences equally across the 16 cells. Its standard error is the square root of the sum of each cell's sample variance divided by its sample size, divided by 16. Report the estimate, standard error and two-sided 95% paired normal interval in percentage points, absolute win share by arm, number of deals with different win shares and bid-change counts. The endpoint has one comparison.

A lower bound above +1 percentage point supports a practically meaningful advantage of the full planner. An upper bound below −1 supports a practically meaningful advantage of CAP. An entire interval strictly inside [−1,+1] supports practical equivalence at this resolution against this roster. An interval entirely above zero or below zero can support the direction even when practical superiority or equivalence remains unresolved. Any other interval leaves the corresponding question open. The experiment makes no cross-roster or human claim.

Start two persistent, single-CPU JVM workers only after the main factorial bank reports completion. Run to the fixed target or the existing 2026-12-07 14:27:43 UTC deadline. Record each terminal receipt in a resume-safe SQLite ledger. No outcome-driven stopping, partial result, sample expansion or update to either policy. If the target is incomplete at the deadline, report completion counts only.
