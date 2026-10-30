def moe_sum_topk2_u(
    input_ptr, output_ptr, num_tokens, topk, hidden_size,
    input_stride_token, input_stride_topk, input_stride_hidden,
    output_stride_token, output_stride_hidden, BLOCK_SIZE: gl.constexpr,
):
    token_idx = gl.program_id(0)
    block_idx = gl.program_id(1)
    offsets = block_idx * BLOCK_SIZE + gl.arange(
        0, BLOCK_SIZE, layout=gl.BlockedLayout([1], [64], [2], [0])
    )
    mask = offsets < hidden_size
    if token_idx >= num_tokens:
        return
    base = input_ptr + token_idx * input_stride_token
    expert0 = gl.load(base + offsets, mask=mask, other=0.0)
    expert1 = gl.load(base + input_stride_topk + offsets, mask=mask, other=0.0)
    acc = expert0.to(gl.float32) + expert1.to(gl.float32)
    gl.store(output_ptr + token_idx * output_stride_token + offsets, acc, mask=mask)
