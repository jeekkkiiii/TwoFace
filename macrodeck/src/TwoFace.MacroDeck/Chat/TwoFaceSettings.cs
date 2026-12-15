using System.Globalization;

namespace TwoFace.MacroDeck.Chat;

/// <summary>Where TwoFace runs. The defaults match a TwoFace on this PC with its default port.</summary>
public sealed record TwoFaceSettings(string Host, int Port, string? Token)
{
	public const string DefaultHost = "127.0.0.1";

	public const int DefaultPort = 8765;

	public static TwoFaceSettings Default { get; } = new(DefaultHost, DefaultPort, null);

	/// <summary>The same socket TwoFace's OBS dock uses: chat, clear and status events in, dock commands out.</summary>
	public Uri SocketUri
	{
		get
		{
			var query = "role=dock";
			if (!string.IsNullOrWhiteSpace(Token))
			{
				query += "&token=" + Uri.EscapeDataString(Token.Trim());
			}

			return new UriBuilder("ws", Host, Port, "/ws") { Query = query }.Uri;
		}
	}

	public static bool TryParsePort(string? text, out int port)
	{
		// The host stores a number field as text, and may write it as "8765" or "8765.0".
		port = 0;
		if (!double.TryParse(text, NumberStyles.Float, CultureInfo.InvariantCulture, out var value)
			|| value != Math.Floor(value) || value is < 1 or > 65535)
		{
			return false;
		}

		port = (int)value;
		return true;
	}

	public static bool IsValidHost(string? host)
	{
		return !string.IsNullOrWhiteSpace(host) && Uri.CheckHostName(host.Trim()) != UriHostNameType.Unknown;
	}
}
