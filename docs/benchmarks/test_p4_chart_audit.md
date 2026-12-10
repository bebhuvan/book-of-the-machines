As a forensic extraction from p.4, Figure 1 is a two-panel
side-by-side training trajectory plot for DeepSeek-R1-Zero.
A training step is defined in the caption as ``a single policy
update operation.''

### Figure 1(a) - Left - Accuracy

**Title as printed:** 
`DeepSeek-R1-Zero AIME accuracy during training`

**Axes:**
- X-axis: `Steps` - 0 to 10,000, major ticks labelled 0, 2000, 4000, 6000, 8000, 10000
- Y-axis: `Accuracy` - labelled 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9
- Dashed grid in both directions

**Legend - upper left, in order:**
1. Blue solid line with circular markers: `r1-zero-pass@1`
2. Red solid line with circular markers: `r1-zero-cons@16`
3. Green dashed horizontal line: `human participants`

**Horizontal reference line:**
Green dashed line continuous across the full x-range at $\approx$ 0.375-0.38 accuracy, just below the 0.4 gridline.
Caption: ``The baseline is the average score achieved by human participants in the AIME competition.''

**Series trajectories - approximate visual read:**

1. **r1-zero-pass@1 - blue**
   - Start: $\approx$ 0.16 at $\approx$ 200 steps. Text in §2.3 corroborates: ``jumping from an initial 15.6% to 77.9%.''
   - End: $\approx$ 0.77-0.78 at 10,000 steps - final point $\approx$ 0.775
   - Trajectory: Steep rise 0-3,500 steps to $\approx$ 0.58, then slow, oscillatory rise 3,500-8,000 steps to $\approx$ 0.67, then second rise 8,200-10,000 steps to $\approx$ 0.77

2. **r1-zero-cons@16 - red**
   - Start: $\approx$ 0.25-0.26 at $\approx$ 200 steps
   - End: $\approx$ 0.867 flat from $\approx$ 8,400 to 10,000 steps
   - Trajectory: Always above pass@1 by $\approx$ 0.09-0.22. Steep rise to $\approx$ 0.57 by $\approx$ 1,200 steps, plateau $\approx$ 0.76-0.80 from 3,500-8,200 steps, then saturation.

**Notable inflection points in 1(a):**
- **$\approx$ 1,200-1,400 steps:** pass@1 first peaks $\approx$ 0.41, then dips/plateaus at the human baseline $\approx$ 0.375-0.38 at 1,500-2,200 steps. cons@16 crosses human baseline earlier, $\approx$ 600-800 steps.
- **$\approx$ 1,200 / 1,600 steps - red dip:** cons@16 $\approx$ 0.57 $\rightarrow$ 0.49
- **$\approx$ 2,900 steps:** cons@16 local peak $\approx$ 0.73, pass@1 $\approx$ 0.53, followed by dip at $\approx$ 3,200 steps
- **$\approx$ 3,500-4,000 steps:** End of steep phase. pass@1 plateaus $\approx$ 0.58-0.60, cons@16 plateaus $\approx$ 0.76-0.77
- **$\approx$ 5,200 steps:** pass@1 spike $\approx$ 0.63 then fall to $\approx$ 0.54 at $\approx$ 5,400 steps, a visible non-monotonic dip
- **$\approx$ 6,400 steps:** cons@16 spike $\approx$ 0.87, then fall to $\approx$ 0.77 at $\approx$ 6,900 steps
- **$\approx$ 6,500-8,200 steps:** Both series oscillate in a narrow band: pass@1 0.65-0.69, cons@16 0.80-0.84
- **$\approx$ 8,400 steps onwards:** cons@16 reaches a hard ceiling and is plotted as a perfectly flat line at $\approx$ 0.867 to 10,000 steps. pass@1 simultaneously begins its second sustained rise: $\approx$ 0.68 at 8,300 $\rightarrow$ $\approx$ 0.74 at 8,800 $\rightarrow$ $\approx$ 0.77 at 9,200-10,000

### Figure 1(b) - Right - Response Length

**Title as printed:**
`DeepSeek-R1-Zero average length per response during training`

**Axes:**
- X-axis: `Steps` - 0 to $\approx$ 10,500, ticks labelled 0, 2000, 4000, 6000, 8000, 10000
- Y-axis: `Average length per response` - 0 to 20,000, ticks labelled 0, 2500, 5000, 7500, 10000, 12500, 15000, 17500, 20000
- Dashed grid

**Legend:** None printed. Single series shown as:
- Dark blue central jagged line = mean average length
- Light blue shaded band around it = spread/variance of response lengths at that step, widening dramatically later in training

**Trajectory - approximate visual read:**
- Start: $\approx$ 500-700 tokens at step 0
- $\approx$ 2,000 steps: $\approx$ 2,000-2,500
- $\approx$ 4,000 steps: $\approx$ 4,000-4,500, with shaded excursions to $\approx$ 9,000
- $\approx$ 6,000 steps: $\approx$ 5,500-6,500
- $\approx$ 8,000 steps: $\approx$ 7,000-9,000
- End $\approx$ 10,000-10,500 steps: mean $\approx$ 12,500-15,000, shaded band $\approx$ 10,000 to 20,000

End value is therefore roughly a 20-25x increase over start.

**Notable inflection points in 1(b):**
- **0-4,000 steps:** Slow, near-linear growth with modest variance. Mean curve is comparatively smooth.
- **$\approx$ 3,800-4,200 steps:** First large variance spike in shaded band, reaching $\approx$ 9,000 while mean remains $\approx$ 4,000.
- **$\approx$ 4,000-8,200 steps:** Continued gradual growth, mean $\approx$ 4,000 $\rightarrow$ $\approx$ 8,000, variance band gradually widening to $\approx$ $\pm$2,000-3,000.
- **$\approx$ 8,200-8,600 steps - sharp inflection:** Mean jumps abruptly from $\approx$ 9,000 to $\approx$ 12,500-13,500 in <400 steps. This is the steepest segment in the entire panel.
- **8,600-10,500 steps:** High plateau with extreme jitter. Mean oscillates $\approx$ 12,000-15,500, individual excursions in shading reach the 20,000 top of the axis at $\approx$ 9,500 steps and fall to $\approx$ 10,000. No further monotonic trend is resolvable - variance dominates.

### Cross-panel correlation noted in figure

The $\approx$ 8,200-8,400 step inflection occurs in both panels simultaneously:
- 1(b) length surge $\approx$ 9k $\rightarrow$ 13k mean tokens
- 1(a) cons@16 saturation at $\approx$ 0.867 and pass@1 resumption of rise

Caption for 1(b): ``The average response length of DeepSeek-R1-Zero on the training set during the RL process. DeepSeek-R1-Zero naturally learns to solve reasoning tasks with more thinking time.''

### Caption / text corroboration

Printed caption, verbatim in substance:
> Figure 1 | (a) AIME accuracy of DeepSeek-R1-Zero during training. AIME takes a mathematical problem as input and a number as output, illustrated in Table 32. Pass@1 and Cons@16 are described in Supplementary D.1. The baseline is the average score achieved by human participants in the AIME competition. (b) The average response length of DeepSeek-R1-Zero on the training set during the RL process. DeepSeek-R1-Zero naturally learns to solve reasoning tasks with more thinking time. Note that a training step refers to a single policy update operation.

§2.3, p.4-5, explicitly ties 1(a) to ``AIME 2024'' and gives the pass@1 endpoints 15.6% $\rightarrow$ 77.9%, matching the visual start/end above.

**Forensic limitation:** Values in 1(b) after $\approx$ 8,500 steps and the exact human baseline in 1(a) cannot be read to more than $\approx$ $\pm$500 tokens and $\approx$ $\pm$0.005 accuracy respectively from the printed raster; the flat cons@16 ceiling at 0.867 is, however, unambiguous in the plot.