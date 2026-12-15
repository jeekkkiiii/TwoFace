using MacroDeck.Sdk.Ui;
using MacroDeck.Ui.Model.Events;
using MacroDeck.Ui.Model.Nodes;
using MacroDeck.Ui.Model.Patches;
using MacroDeck.Ui.Runtime;

namespace TwoFace.MacroDeck.Widget;

/// <summary>
/// Who raised the event being dispatched, for the length of that dispatch. A press handler reads it before its
/// first await, so a dialog opens on the device that was tapped.
/// </summary>
public sealed class UiOriginScope
{
	private readonly AsyncLocal<IUiEventOrigin?> _current = new();

	public IUiEventOrigin? Current => _current.Value;

	internal void Run(IUiEventOrigin? origin, Action dispatch)
	{
		var previous = _current.Value;
		_current.Value = origin;
		try
		{
			dispatch();
		}
		finally
		{
			_current.Value = previous;
		}
	}
}

/// <summary>Adapts a <see cref="UiView"/> to the host's session contract, and lets the view go when it closes.</summary>
public sealed class ViewSession : IUiSession
{
	private readonly UiView _view;

	private readonly UiOriginScope? _origins;

	public ViewSession(UiView view, UiOriginScope? origins = null)
	{
		_view = view;
		_origins = origins;
		_view.Changed += (_, _) => Changed?.Invoke(this, EventArgs.Empty);
		_view.HandlerFaulted += (_, fault)
			=> Faulted?.Invoke(this, new UiSessionFaultedEventArgs(fault.Exception.Message, fault.Exception));
	}

	public event EventHandler? Changed;

	public event EventHandler<UiSessionFaultedEventArgs>? Faulted;

	public UiTree BuildTree() => _view.Tree;

	public IReadOnlyList<UiPatch> DrainPatches() => _view.DrainPatches();

	public void Dispatch(UiEvent uiEvent) => _view.Dispatch(uiEvent);

	public void Dispatch(UiEvent uiEvent, IUiEventOrigin origin)
	{
		if (_origins is null)
		{
			_view.Dispatch(uiEvent);
			return;
		}

		_origins.Run(origin, () => _view.Dispatch(uiEvent));
	}

	public ValueTask DisposeAsync()
	{
		_view.Dispose();
		return ValueTask.CompletedTask;
	}
}
