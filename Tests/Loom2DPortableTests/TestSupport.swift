func sequence(_ values: [Float]) -> () -> Float {
    var index = 0
    return {
        let value = values[index % values.count]
        index += 1
        return value
    }
}

func seeded(_ seed: UInt32) -> () -> Float {
    var state = seed
    return {
        state = state &* 1664525 &+ 1013904223
        return Float(state >> 8) / Float(1 << 24)
    }
}
