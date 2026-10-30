def moe_sum_kernel_443b0376d4(input_ptr, output_ptr, num_tokens, topk, hidden_size, input_stride_token, input_stride_topk, input_stride_hidden, output_stride_token, output_stride_hidden, BLOCK_SIZE: gl.constexpr):
    """HCU helper SHA256: 64e253bc2ea2d0226c3aa239e6a8d880a9a88457caf7a1c38287b1279c838b63"""
    token_idx = __h81.freeze(gl.program_id(0))
    block_idx = __h81.freeze(gl.program_id(1))
    hidden_start = __h81.freeze(__h81.to_auto(block_idx) * __h81.to_auto(BLOCK_SIZE))
    hidden_offsets = __h81.freeze(__h81.to_auto(hidden_start) + __h81.arange(0, __h81.to_auto(BLOCK_SIZE), layout=gl.BlockedLayout([1], [64], [2], [0])), _layout=gl.BlockedLayout([1], [64], [2], [0]))
    hidden_mask = __h81.freeze(__h81.compare(__h81.to_auto(hidden_offsets), __h81.to_auto(hidden_size), 'lt'), _layout=gl.BlockedLayout([1], [64], [2], [0]))
    if __h81.compare(__h81.to_auto(token_idx), __h81.to_auto(num_tokens), 'ge'):
        return
    acc = __h81.freeze(__h81.zeros((__h81.to_auto(BLOCK_SIZE),), dtype=gl.float32), _layout=gl.BlockedLayout([1], [64], [2], [0]))
    input_base = __h81.freeze(__h81.to_auto(input_ptr) + __h81.to_auto(token_idx) * __h81.to_auto(input_stride_token))
    for expert_idx in range(__h81.to_auto(topk)):
        expert_ptr = __h81.freeze(__h81.to_auto(input_base) + __h81.to_auto(expert_idx) * __h81.to_auto(input_stride_topk))
        expert_data = __h81.freeze(__h81.load(__h81.to_auto(expert_ptr) + __h81.to_auto(hidden_offsets), mask=__h81.to_auto(hidden_mask), other=0.0, _layout=gl.BlockedLayout([1], [64], [2], [0])), _layout=gl.BlockedLayout([1], [64], [2], [0]))
        acc = __h81.freeze(__h81.to_auto(acc) + __h81.to_auto(expert_data), _layout=gl.BlockedLayout([1], [64], [2], [0]))
    output_ptr_pos = __h81.freeze(__h81.to_auto(output_ptr) + __h81.to_auto(token_idx) * __h81.to_auto(output_stride_token) + __h81.to_auto(hidden_offsets), _layout=gl.BlockedLayout([1], [64], [2], [0]))
    __h81.store(__h81.to_auto(output_ptr_pos), __h81.cast(acc, gl.float16) if __h81.compare(__h81.pointer_element_type(__h81.to_auto(input_ptr), True), gl.float16, 'eq') else __h81.to_auto(acc), mask=__h81.to_auto(hidden_mask), _layout=gl.BlockedLayout([1], [64], [2], [0]))
