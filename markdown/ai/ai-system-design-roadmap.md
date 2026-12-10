# AI System Design Roadmap

Training changes a model's weights using examples. Inference uses the learned weights to compute an output for a new input. Start with one weight and one prediction. Then trace the same operations in a language model until you can explain what an inference server has to compute, store, and schedule.

## 1. Learning and prediction

| Concept | Work it out by hand |
|---|---|
| A model and its weights | Compute a prediction from two inputs and two weights. Change one weight and predict how the output moves. |
| Loss and a weight update | Compare a prediction with its target. Calculate the error, then follow one gradient step. Explain which values change during training and which stay fixed during inference. |
| Neural networks | Multiply a vector by a small matrix. Follow the result through a nonlinear activation and a second layer. Track the shape of the numbers at each step. |
| Generalization | Fit a few examples, then measure the error on an unseen example. Explain why lower training loss can coexist with worse performance on new data. |

For the first exercise, let the model predict `w × x`. With `w = 2` and `x = 2`, the prediction is `4`. If the target is `6`, the loss `½(prediction − target)²` is `2`. For this input, increasing the weight increases the prediction, which moves it toward `6`. A gradient step with learning rate `0.1` moves the weight to `2.4` and the prediction to `4.8`. At inference, that weight can make a prediction for a new input such as `x = 3` without a weight update. [PyTorch walkthrough of training gradients](https://docs.pytorch.org/tutorials/beginner/basics/autogradqs_tutorial.html)

## 2. How a language model generates text

Use a toy vocabulary that maps `the`, `cat`, and `sat` to single tokens. In the training sequence `the cat sat`, `cat` is the next-token target after `the`, and `sat` is the target after `the cat`. At inference the model produces scores for candidate tokens from the available prefix. Once a token is chosen, it becomes part of the prefix used to choose the next one. [Stanford CS336](https://cs336.stanford.edu/spring2025/)

| Concept | Work it out by hand |
|---|---|
| Tokens and embeddings | Turn `the cat` into two token IDs and look up a vector for each. Distinguish the token ID, the learned embedding, and the vector that later layers compute for that token in context. |
| Next-token scores and probabilities | Convert three scores to probabilities with softmax. Choose the highest-scoring token, then compare that with sampling from the distribution. |
| Causal self-attention | Compute one attention row. A query is compared with keys to produce weights, and those weights combine the values. Mask the position for `sat` when computing the representation for `cat` in the training sequence. [Attention Is All You Need](https://arxiv.org/abs/1706.03762) |
| A decoder-only Transformer | Trace `the cat` through embeddings, position information, attention, and a feed-forward layer to the vocabulary scores. Trace a second generation step after appending one token. |

Learn the math where it first appears. Use dot products and matrix shapes for layers, probabilities for token selection, and gradients for weight updates. Carry the same small examples into code once you can trace them on paper.

## 3. How one request uses a GPU

During **prefill**, the model processes the prompt and computes the state needed to start generation. During **decode**, each step in ordinary autoregressive generation extends the sequence. The attention keys and values for previous positions can be kept in a **KV cache** so later steps can reuse them. [PagedAttention](https://arxiv.org/abs/2309.06180)

| Concept | Work it out by hand |
|---|---|
| Prefill and decode | Trace which tokens enter the model on each step and when the first output becomes available. |
| KV cache | For `the cat`, show which keys and values are already stored when processing the next token. Calculate the bytes per token from layer count, KV heads, vector size, and precision. |
| GPU work and memory | Separate model weights, temporary tensors, and request state. Compare how long an operation can take to perform its arithmetic with how long it can take to move its data. |
| Latency measurement | Mark request arrival, first token, and completion on a timeline. Trace how a longer prompt and a longer output change different parts of the timeline. |

## 4. How requests share a server

Run two requests through a toy server. A long prompt arrives while a short answer is already streaming. Trace when each request gets compute time, how much KV memory each holds, and when that memory is released. Compare a fixed batch with continuous batching, where the set of active requests can change between engine steps. Then add a finite memory budget and decide when the server should queue or reject another request. [Orca](https://www.usenix.org/conference/osdi22/presentation/yu)

At this point, revisit the post's diagrams. For each box, explain what it does, what state it owns, and what makes it slow or full. Then study why a larger batch, another replica, or a model split across GPUs would help a specific workload. [Model Serving & GPU Utilization](https://x.com/ConsciousRide/status/2130286561954783652)

## 5. Study cadence

Take one mechanism per session. Trace it with small numbers, change one input, and explain the resulting behavior before moving on. Use small CPU examples for the core exercises. Use a serving engine when you want to verify real GPU performance.

After the foundations, use [AI Foundations](ai-foundations/index.md) for retrieval, tools, and evals, and the [Recommendation System HLD](../system-design/10-problems/15-recommendation-system.md) for training and serving in a predictive ML system.
