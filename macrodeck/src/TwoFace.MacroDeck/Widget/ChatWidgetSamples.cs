using MacroDeck.Ui.Components;
using MacroDeck.Ui.Dsl;
using MacroDeck.Ui.Previews;
using MacroDeck.Ui.Runtime;
using TwoFace.MacroDeck.Chat;

namespace TwoFace.MacroDeck.Widget;

/// <summary>
/// Fixed chat for the widget picker, where nothing is connected yet, and for the developer previews.
/// </summary>
public static class ChatWidgetSamples
{
	public static TwoFaceChatState Chatting { get; } = new(
		TwoFaceLink.Connected,
		new TwoFaceStatus(Paused: false, EmoteOnly: false, Glaze: true, Stopped: false, Brain: "Chat is live")
		{
			Moods = ["troll"],
			Category = "Just Chatting",
			Discord = "Discord: off"
		},
		[
			new ChatLine("m1", "PixelPirate", "#ff7f50", "chat, left or right?? KEKW"),
			new ChatLine("m2", "lurk_lord", "#1e90ff", "KEKW"),
			new ChatLine("m3", "BackseatBarry", "#9acd32", "go left, the chest is behind the waterfall"),
			new ChatLine("m4", "ModMolly", "#00ff7f", "hydrate"),
			new ChatLine("m5", "newbie_nina", "#da70d6", "what game is this"),
			new ChatLine("m6", "DoomerDave", "#b22222", "we're never beating this boss")
		]);

	public static UiElement Sample() => ChatWidgetView.Build(new UiState<TwoFaceChatState>(Chatting));

	[UiPreview("Chatting", Profile = UiPreviewProfiles.Widget)]
	public static UiElement PreviewChatting() => Sample();

	[UiPreview("Paused", Profile = UiPreviewProfiles.Widget)]
	public static UiElement PreviewPaused() => ChatWidgetView.Build(
		new UiState<TwoFaceChatState>(Chatting with { Status = Chatting.Status with { Paused = true, Glaze = false } }));

	[UiPreview("Long message", Profile = UiPreviewProfiles.Widget)]
	public static UiElement PreviewLongMessage() => ChatWidgetView.Build(
		new UiState<TwoFaceChatState>(Chatting with
		{
			Lines =
			[
				.. Chatting.Lines,
				new ChatLine("m7", "AnAbsurdlyLongViewerNameThatKeepsGoing", null,
					"this is a really long message that goes on and on to see how the widget wraps it across several lines without breaking the layout")
			]
		}));

	[UiPreview("Waiting for chat", Profile = UiPreviewProfiles.Widget)]
	public static UiElement PreviewEmpty() => ChatWidgetView.Build(
		new UiState<TwoFaceChatState>(TwoFaceChatState.Connected with { Status = Chatting.Status }));

	[UiPreview("TwoFace not running", Profile = UiPreviewProfiles.Widget)]
	public static UiElement PreviewOffline() => ChatWidgetView.Build(
		new UiState<TwoFaceChatState>(TwoFaceChatState.Offline));

	[UiPreview("Connecting", Profile = UiPreviewProfiles.Widget)]
	public static UiElement PreviewConnecting() => ChatWidgetView.Build(
		new UiState<TwoFaceChatState>(TwoFaceChatState.Connecting));

	[UiPreview("Controls", Profile = UiPreviewProfiles.Widget)]
	public static UiElement PreviewControls() => ControlsWidgetView.Build(
		new UiState<TwoFaceChatState>(Chatting), NoControls.Instance);

	[UiPreview("Controls while paused", Profile = UiPreviewProfiles.Widget)]
	public static UiElement PreviewControlsPaused() => ControlsWidgetView.Build(
		new UiState<TwoFaceChatState>(Chatting with { Status = Chatting.Status with { Paused = true, EmoteOnly = true } }),
		NoControls.Instance);

	[UiPreview("Controls, TwoFace not running", Profile = UiPreviewProfiles.Widget)]
	public static UiElement PreviewControlsOffline() => ControlsWidgetView.Build(
		new UiState<TwoFaceChatState>(TwoFaceChatState.Offline), NoControls.Instance);

	[UiPreview("Game picker", Profile = UiPreviewProfiles.Widget)]
	public static UiElement PreviewPicker() => CategoryPickerView.Build(
		new TwoFaceOptions(
			[
				new TwoFaceCategory("Just Chatting", "Not a game"),
				new TwoFaceCategory("Music", "Not a game"),
				new TwoFaceCategory("Minecraft", "Sandbox and survival"),
				new TwoFaceCategory("Fortnite", "Shooters")
			],
			ControlsWidgetView.DefaultMoods),
		"Just Chatting");

	private sealed class NoControls : ITwoFaceControls
	{
		public static NoControls Instance { get; } = new();

		public Task<bool> SendAsync(Func<TwoFaceStatus, object> message, CancellationToken cancellationToken = default)
			=> Task.FromResult(false);
	}
}
