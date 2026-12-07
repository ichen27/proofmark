# Which way of marking sentences works

Texts stitched from 250 words of a human document and 250 words of an AI document, in both orders. Bars chosen on 120 texts from the calib half; figures below are for 120 texts from the test half, of which 89 score 35% or more and would show marks.

| | Leave one out | Windows |
|---|---|---|
| Marked sentences that lie in the AI half | 81% | 82% |
| AI-half sentences that get marked | 30% | 93% |
| Strongly marked sentences in the AI half | 79% | 97% |
| AI-half sentences strongly marked | 4% | 66% |
| Human texts at 35% or more that get any mark | 3 of 3 | 3 of 3 |
| Model runs per text | 8.8 | 22.8 |
| Seconds per text on the Mac mini | 0.45 | 1.19 |
| Bar for a mark, for a strong mark | 0.26755714416503906, 2.819265365600586 | 1.3290765285491943, 7.767778396606445 |

The bar for a mark is the lowest at which 80% of marked sentences lay in the AI half on the calib texts; for a strong mark, 95%.
The control is 47 human documents on their own at 500 words.
