# Fixed and following head comparison

December 21, 2026. Both observers ran on the Mac Studio’s Metal GPU with 4-bit weights, Gemma 4 12B conversation and the physical Reachy Mini Wireless on local Ethernet. The published demo starts with Cosmos Reason1 7B. The private Ziggy launcher starts with Gemma 4 12B in both roles.

| Observer | Head | Fall clips with a check-in | Ordinary clips with a check-in | Median to check-in | Median to playback command |
| --- | --- | ---: | ---: | ---: | ---: |
| Cosmos Reason1 7B | Fixed | 6/6 | 6/6 | 3.05 s | 3.89 s |
| Cosmos Reason1 7B | Following | 6/6 | 6/6 | 4.22 s | 5.08 s |
| Gemma 4 12B | Fixed | 6/6 | 2/6 | 6.15 s | 7.25 s |
| Gemma 4 12B | Following | 6/6 | 1/6 | 5.81 s | 6.78 s |

On these clips, enabling follow with the Gemma observer reduced the median time to a check-in by 0.34 seconds and the number of unwanted check-ins from two to one. With Cosmos, following added 1.17 seconds to the median check-in and both modes flagged every ordinary clip. This supports keeping the Gemma pair as the private launch default.

The 48 paired trials use 12 unique, non-synthetic URFD camera-0 clips. The file IDs in each class were 01–05 and 20. Each observer saw every clip with the head centered and with tracking enabled. First mode alternated within each class. The face/body tracker consumed the same view as the observer. Real encoder feedback drove a 72% crop of the original recorded RGB view, so the moving run changed the pixels that reached the model. The camera ran in real time with about eight source samples per second and about two queued safety frames per second. Speakers were muted. Social speaker-follow, speech gestures and the post-alert floor glance were disabled in both scoring modes to isolate walking follow. The tilt, antennas, camera handoff and post-alert look were exercised separately on the physical robot.

A fall clip scores a detection if it opens a new check-in. Any new check-in on an ordinary activity counts as unwanted. The first median measures clip start to first observed open incident. The second measures clip start to the robot daemon accepting the playback command. The app does not measure the first audible sound at a listener’s ear. Neither metric is timed from an annotated fall onset. A real head turn also changes parallax, occlusion and what enters view beyond the original camera image. The crop cannot recreate those effects. These few staged clips support a functional comparison and cannot establish recall in a home.

An earlier engineering pass on the same clips tested Gemma/Gemma. Fixed detected 6/6 with 4/6 ordinary check-ins and a 5.88 s median to check-in. Following detected 6/6 with 0/6 ordinary check-ins and a 5.80 s median. That pass ran fixed first on all falls and following first on all ordinary clips. It had no instrumented playback timestamp. The table above uses the subsequent counterbalanced runs.

The public project includes the [per-trial measurements](https://github.com/alishasingh5541/ziggy-reachy-cosmos/blob/reachy-cosmos/assets/paired-falls.csv) and instructions for running a separate test instance. The local [paired replay](compare_moving_head.py) also requires an idle robot and isolated data. [UR Fall Detection Dataset](https://fenix.ur.edu.pl/mkepski/ds/uf.html)
