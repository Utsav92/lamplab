using UnrealBuildTool;
public class LampFilm : ModuleRules
{
	public LampFilm(ReadOnlyTargetRules Target) : base(Target)
	{
		PCHUsage = PCHUsageMode.UseExplicitOrSharedPCHs;
		PublicDependencyModuleNames.AddRange(new string[] { "Core", "CoreUObject", "Engine", "Json", "CinematicCamera", "RenderCore", "ImageCore" });
	}
}
