// SPDX-License-Identifier: GPL-2.0

#include "vmlinux.h"

#include <bpf/bpf_helpers.h>
#include <bpf/bpf_core_read.h>
#include <bpf/bpf_tracing.h>

char LICENSE[] SEC("license") = "GPL";

/*
 * 替代 selftests 中的 BPF_STRUCT_OPS
 */
#ifndef BPF_PROG
#define BPF_PROG(name, args...) name(args)
#endif

/*
 * key=0
 * value=user cwnd
 */
 struct flow_key {
    __u32 saddr;
    __u32 daddr;

    __u16 sport;
    __u16 dport;
}flow_key;

static __always_inline
void build_flow_key(struct sock *sk,
               struct flow_key *key)
{
    struct inet_sock *inet;

    inet = (struct inet_sock *)sk;

    key->saddr = BPF_CORE_READ(sk, __sk_common.skc_rcv_saddr);

    key->daddr = BPF_CORE_READ(sk, __sk_common.skc_daddr);

    key->sport = BPF_CORE_READ(sk, __sk_common.skc_num);

    key->dport = BPF_CORE_READ(sk, __sk_common.skc_dport);
}

// 如果需要添加多个数据 value可以使用结构体，或者创建多个结构体
struct {
    __uint(type, BPF_MAP_TYPE_HASH);
    __uint(max_entries, 1024);
    __type(key, flow_key);
    __type(value, __u32);
} cwnd_map SEC(".maps");

/*
 * 直接转换
 */
static __always_inline struct tcp_sock *
tcp_sk(const struct sock *sk)
{
    return (struct tcp_sock *)sk;
}

static __always_inline __u32
lookup_cwnd(struct sock *sk)
{
    __u32 *cwnd;
    struct flow_key key;
    build_flow_key(sk, &key);
    // bpf_printk("cwnd key addr: 0x%x -> 0x%x\n", key.saddr, key.daddr);
    // bpf_printk("cwnd key port: %u -> %u\n", key.sport, key.dport);
    
    cwnd = bpf_map_lookup_elem(&cwnd_map, &key);

    if (!cwnd)
        return 4;

    return *cwnd;
}

/*
 * 初始化
 */
SEC("struct_ops/noop_init")
void BPF_PROG(noop_init, struct sock *sk)
{
    __u32 cwnd_init = 10;
    struct flow_key key;
    build_flow_key(sk, &key);
    // 不存在则创建
    long ret = bpf_map_update_elem(&cwnd_map, &key, &cwnd_init, BPF_ANY);
    if (ret) {
        bpf_printk("Error in init cwnd.");
    }
}

SEC("struct_ops/noop_cong_avoid")
void BPF_PROG(noop_cong_avoid, struct sock *sk, __u32 ack, __u32 acked)
{
    struct tcp_sock *tp = tcp_sk(sk);

    __u32 target_cwnd = lookup_cwnd(sk);
    if (tp->snd_cwnd != target_cwnd) {
        tp->snd_cwnd = target_cwnd;
        tp->snd_ssthresh = target_cwnd;
    }
}
/*
 * ssthresh
 */
SEC("struct_ops/noop_ssthresh")
__u32 BPF_PROG(noop_ssthresh, struct sock *sk)
{
    struct tcp_sock *tp = tcp_sk(sk);

    return tp->snd_cwnd;
}

/*
 * undo
 */
SEC("struct_ops/noop_undo_cwnd")
__u32 BPF_PROG(noop_undo_cwnd, struct sock *sk)
{
    struct tcp_sock *tp = tcp_sk(sk);

    return tp->snd_cwnd;
}

SEC("struct_ops/noop_release")
void BPF_PROG(noop_release, struct sock *sk)
{
    struct flow_key key;

    build_flow_key(sk, &key);
    bpf_map_delete_elem(&cwnd_map, &key);
}

/*
 * Linux 6.2 tcp_congestion_ops
 */
SEC(".struct_ops")
struct tcp_congestion_ops noop = {
    .name = "noop",
    .init = (void *)noop_init,
    .ssthresh = (void *)noop_ssthresh,
    .undo_cwnd = (void *)noop_undo_cwnd,
    .cong_avoid = (void *)noop_cong_avoid,
    .release = (void *)noop_release
    // .cong_control = (void *)noop_cong_control,
};