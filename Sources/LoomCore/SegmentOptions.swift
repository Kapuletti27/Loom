import Foundation

public struct LoomSegmentOption: Equatable {
    public let id: String
    public let title: String
    public let icons: [String]

    public static func read(_ value: Value) -> [LoomSegmentOption] {
        return (value.asList ?? []).enumerated().map { index, option in
            let identity = named(option)
            return LoomSegmentOption(id: identity?.id ?? String(index), title: identity?.title ?? option.text,
                                     icons: identity.map { icons($0.fields) } ?? [])
        }
    }

    public static func index(of id: String, occurrence: Int = 0, in value: Value) -> Int? {
        guard occurrence >= 0, let values = value.asList else { return nil }
        return values.indices.lazy.filter { (named(values[$0])?.id ?? String($0)) == id }.dropFirst(occurrence).first
    }

    private static func named(_ option: Value) -> (id: String, title: String, fields: LoomRecord)? {
        guard case let .record(fields) = option, let id = fields["id"]?.asString, let title = fields["title"]?.asString else { return nil }
        return (id, title, fields)
    }

    private static func icons(_ fields: LoomRecord) -> [String] {
        if let list = fields["icons"]?.asList {
            return list.compactMap { $0.asString }.filter { !$0.isEmpty }
        }
        guard let icon = fields["icon"]?.asString, !icon.isEmpty else { return [] }
        return [icon]
    }
}
