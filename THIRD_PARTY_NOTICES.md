# Attribution and licensing

EvalAnchor code and its explicitly labelled synthetic cases/outputs are MIT.
The project is an integration and independently written implementation, not a renamed upstream fork.

- **Inspect AI**: MIT, UK AI Security Institute / Meridian Labs and contributors. Optional installed dependency; public Task/Sample/Scorer/log APIs are called. [Source and license](https://github.com/UKGovernmentBEIS/inspect_ai).
- **Promptfoo**: MIT, Promptfoo contributors. Installed separately for validation. Generated provider wrappers call its documented interfaces; contract scoring runs locally after import. [Source and license](https://github.com/promptfoo/promptfoo).
- **Transformers**: Apache-2.0; **PyTorch**: BSD-style license. Optional local inference dependencies, not vendored in the release.
- **Qwen2.5-0.5B-Instruct**: Apache-2.0 according to its model repository. Local smoke work reuses separately installed weights; weights are not included. [Model repository](https://huggingface.co/Qwen/Qwen2.5-0.5B-Instruct).
- **promptstats**, **FastChat**, **AlpacaEval**, **Inspect**, **Evidently** and the other audited projects are credited in research notes as prior work. No upstream algorithm or evaluation idea is claimed as novel merely because it is implemented here.
- **τ-bench / τ²-bench**: the [Sierra research project](https://github.com/sierra-research/tau2-bench) informed the comparison of state-based task evaluation and tool execution. OrderOps uses independently authored code, policies, cases, and scripted user events; its scores are separate from the external archive review below.
- **Matplotlib** is an optional local plotting dependency used to render the released empirical figures. It is not required by the runtime and its implementation is not vendored.
- **Phoenix** uses ELv2 in the inspected source and was not incorporated; **AlpacaEval data** carries CC BY-NC 4.0 and was not copied. Code and dataset licenses must be checked separately for future integrations.

Framework-generated verification logs contain EvalAnchor's own synthetic cases and outputs. Their framework versions, fixture status and provenance remain explicit. No proprietary third-party dataset, API credential, model checkpoint, or third-party source checkout is distributed with this project.


## Historical results reviewed in v0.4

- The [τ²-bench 2025 results](https://github.com/sierra-research/tau2-bench/tree/fc0055dc4e0a316c3f83133267fbd6faaa770992/data/tau2/results/final) are released under [Sierra Research's MIT license](https://github.com/sierra-research/tau2-bench/blob/fc0055dc4e0a316c3f83133267fbd6faaa770992/LICENSE). The compact ledgers preserve trial outcomes, tool names, source indices and limited refund comparisons. They exclude raw transcripts. No scoring changes, official rerun or upstream endorsement are implied.
- [AgentUQ trajectories](https://huggingface.co/datasets/changdae/tau2-uq-artifacts/tree/30101eb91ab7d8c6e52b2d41c7fc6bd7c17c3180/trajectories) are marked MIT on the [dataset card](https://huggingface.co/datasets/changdae/tau2-uq-artifacts). We store file identifiers and a narrow coverage check on two airline files. [AgentUQ code](https://github.com/deeplearning-wisc/agentuq).
- See [provenance, limitations and instructions](docs/reliability.md). Downloading the original files is optional.

### Sierra Research license

MIT License

Copyright (c) 2025 Sierra Research

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.

## Optional scheduling example

The initial three-job example and its original schedule adapt [The Job Shop Problem](https://developers.google.com/optimization/scheduling/job_shop) by Google for Developers, [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The example reorganizes operation start times, adds maintenance windows and simulates concurrent calendar changes. Google example code is not included. [OR-Tools](https://github.com/google/or-tools) is a separately installed, optional Apache-2.0 dependency for the independent solver check.
