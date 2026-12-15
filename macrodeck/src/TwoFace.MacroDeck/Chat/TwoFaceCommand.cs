namespace TwoFace.MacroDeck.Chat;

/// <summary>The OBS dock's quick buttons, which are also what the widget and the action offer.</summary>
public enum TwoFaceCommand
{
	TogglePause,

	ChatNow,

	ToggleEmoteOnly,

	ToggleGlazing,

	Clear
}

public interface ITwoFaceControls
{
	/// <summary>Sends the command if TwoFace is connected. False when it is not, or the send failed.</summary>
	Task<bool> SendAsync(TwoFaceCommand command, CancellationToken cancellationToken = default);
}

public static class TwoFaceCommands
{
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
			_ => throw new ArgumentOutOfRangeException(nameof(command), command, null)
		};
	}
}
