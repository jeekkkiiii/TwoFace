using System.Text.Json;

namespace TwoFace.MacroDeck.Chat;

public enum TwoFaceLink
{
	Connecting,

	Offline,

	Connected
}

public sealed record TwoFaceStatus(bool Paused, bool EmoteOnly, bool Glaze, bool Stopped, string Brain)
{
	public static TwoFaceStatus Unknown { get; } = new(false, false, false, false, string.Empty);
}

/// <param name="Color">A <c>#rrggbb</c> name colour, or null when TwoFace sent none the deck can draw.</param>
public sealed record ChatLine(string Key, string Name, string? Color, string Text);

/// <summary>
/// What the widget shows. Immutable, so a new value is one state write and one patch, from any thread.
/// </summary>
public sealed record TwoFaceChatState(TwoFaceLink Link, TwoFaceStatus Status, IReadOnlyList<ChatLine> Lines)
{
	public const int MaxLines = 40;

	// TwoFace caps its own messages far below this; the cap keeps a tree under the host's limits regardless.
	public const int MaxTextLength = 300;

	public const int MaxNameLength = 40;

	public static TwoFaceChatState Connecting { get; } = new(TwoFaceLink.Connecting, TwoFaceStatus.Unknown, []);

	public static TwoFaceChatState Offline { get; } = new(TwoFaceLink.Offline, TwoFaceStatus.Unknown, []);

	public static TwoFaceChatState Connected { get; } = new(TwoFaceLink.Connected, TwoFaceStatus.Unknown, []);

	/// <summary>
	/// Folds one event from TwoFace's <c>/ws?role=dock</c> socket into the state. Events this widget does not
	/// draw (polls, emote lists) leave it unchanged.
	/// </summary>
	public TwoFaceChatState Apply(JsonElement ev)
	{
		if (ev.ValueKind != JsonValueKind.Object || !ev.TryGetProperty("type", out var type))
		{
			return this;
		}

		return type.GetString() switch
		{
			"chat" => WithLine(ev),
			"clear" => this with { Lines = [] },
			"status" => this with { Status = ReadStatus(ev) },
			_ => this
		};
	}

	private TwoFaceChatState WithLine(JsonElement ev)
	{
		var text = ReadString(ev, "text");
		var name = ReadString(ev, "name");
		if (text.Length == 0 || name.Length == 0)
		{
			return this;
		}

		// A message id is unique for one TwoFace run; replayed history repeats ids we may already hold.
		var key = ev.TryGetProperty("id", out var id) && id.ValueKind == JsonValueKind.Number
			? "m" + id.GetRawText()
			: "m" + Guid.NewGuid().ToString("N");
		if (Lines.Any(line => line.Key == key))
		{
			return this;
		}

		var line = new ChatLine(key, Truncate(name, MaxNameLength), ReadColor(ev), Truncate(text, MaxTextLength));
		var lines = Lines.Count >= MaxLines
			? [.. Lines.Skip(Lines.Count - MaxLines + 1), line]
			: Lines.Append(line).ToList();
		return this with { Lines = lines };
	}

	private static TwoFaceStatus ReadStatus(JsonElement ev)
	{
		return new TwoFaceStatus(
			ReadBool(ev, "paused"),
			ReadBool(ev, "emote_only"),
			ReadBool(ev, "glaze"),
			ReadBool(ev, "stopped"),
			ReadString(ev, "brain"));
	}

	private static string ReadString(JsonElement ev, string name)
	{
		return ev.TryGetProperty(name, out var value) && value.ValueKind == JsonValueKind.String
			? value.GetString()!.Trim()
			: string.Empty;
	}

	private static bool ReadBool(JsonElement ev, string name)
	{
		return ev.TryGetProperty(name, out var value) && value.ValueKind == JsonValueKind.True;
	}

	private static string? ReadColor(JsonElement ev)
	{
		var color = ReadString(ev, "color");
		return color.Length == 7 && color[0] == '#' && color.Skip(1).All(Uri.IsHexDigit)
			? color.ToLowerInvariant()
			: null;
	}

	private static string Truncate(string text, int max)
	{
		return text.Length <= max ? text : string.Concat(text.AsSpan(0, max - 1), "…");
	}
}
