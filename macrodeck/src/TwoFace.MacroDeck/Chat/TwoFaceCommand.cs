namespace TwoFace.MacroDeck.Chat;

/// <summary>The one-press commands: the OBS dock's quick buttons, plus Listen on Discord.</summary>
public enum TwoFaceCommand
{
	TogglePause,

	ChatNow,

	ToggleEmoteOnly,

	ToggleGlazing,

	Clear,

	ToggleDiscord
}

public interface ITwoFaceControls
{
	/// <summary>
	/// Sends the message <paramref name="message"/> builds from TwoFace's last status, if TwoFace is connected.
	/// False when it is not, or the send failed.
	/// </summary>
	Task<bool> SendAsync(Func<TwoFaceStatus, object> message, CancellationToken cancellationToken = default);
}

public static class TwoFaceCommands
{
	public static readonly IReadOnlyList<string> Speeds = ["quiet", "normal", "busy"];

	public static Task<bool> SendAsync(this ITwoFaceControls controls, TwoFaceCommand command, CancellationToken cancellationToken = default)
		=> controls.SendAsync(status => ToMessage(command, status), cancellationToken);

	/// <summary>
	/// The dock's message for a command. The toggles send the opposite of the last status TwoFace reported,
	/// like the dock's own buttons do.
	/// </summary>
	public static object ToMessage(TwoFaceCommand command, TwoFaceStatus status)
	{
		return command switch
		{
			TwoFaceCommand.TogglePause => new { type = status.Paused ? "resume" : "pause" },
			TwoFaceCommand.ChatNow => new { type = "trigger" },
			TwoFaceCommand.ToggleEmoteOnly => new { type = "emote_only", value = !status.EmoteOnly },
			TwoFaceCommand.ToggleGlazing => new { type = "glaze", value = !status.Glaze },
			TwoFaceCommand.Clear => new { type = "clear" },
			TwoFaceCommand.ToggleDiscord => new { type = "discord_listen", value = !status.DiscordListen },
			_ => throw new ArgumentOutOfRangeException(nameof(command), command, null)
		};
	}

	public static object Speed(string speed) => new { type = "speed", value = speed };

	public static object Category(string name) => new { type = "category", value = name };

	public static object Glaze(bool on) => new { type = "glaze", value = on };

	public static object EmoteOnly(bool on) => new { type = "emote_only", value = on };

	public static object DiscordListen(bool on) => new { type = "discord_listen", value = on };

	/// <summary>
	/// The control panel's mood chips: Normal (null) clears every mood, any other adds or removes that one, so
	/// several moods make a mix.
	/// </summary>
	public static object ToggleMood(string? mood, TwoFaceStatus status)
	{
		string[] next = mood is null ? []
			: status.Moods.Contains(mood) ? [.. status.Moods.Where(m => m != mood)]
			: [.. status.Moods, mood];
		return new { type = "mood", value = next };
	}
}
