using UnrealBuildTool;
public class LampFilmEditorTarget : TargetRules
{
	public LampFilmEditorTarget(TargetInfo Target) : base(Target)
	{
		Type = TargetType.Editor;
		DefaultBuildSettings = BuildSettingsVersion.V7;
		IncludeOrderVersion = EngineIncludeOrderVersion.Latest;
		ExtraModuleNames.Add("LampFilm");
	}
}
