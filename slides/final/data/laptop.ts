// The big picture slide (pages/03-big-picture.md): the laptop our model must run on. The reference laptop of goal O3.
// docs/benchmark-protocol.md:9-10 "CPU: Intel Core i5-1130G7 (4 cores, 8 threads)", "RAM: 16 GB".
// docs/smart-goals.md:69: p95 latency measured on this laptop CPU.
export const REFERENCE_LAPTOP = { cpu: 'Intel Core i5-1130G7', cores: 4, threads: 8, ramGb: 16 }
