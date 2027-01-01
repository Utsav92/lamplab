#pragma once
#include "CoreMinimal.h"
#include "Engine/Scene.h"
#include "GameFramework/GameModeBase.h"
#include "FilmDirector.generated.h"

class UStaticMeshComponent;
class ULightComponent;
class UMaterialInstanceDynamic;
class ACineCameraActor;
class FJsonObject;

/** Builds the set from scene.json, plays frames.jsonl one record per tick and saves every frame as a PNG. */
UCLASS()
class AFilmDirector : public AGameModeBase
{
	GENERATED_BODY()
public:
	AFilmDirector();
	virtual void StartPlay() override;
	virtual void Tick(float DeltaSeconds) override;

private:
	struct FLit
	{
		ULightComponent* Light = nullptr;
		float Intensity = 0.f;
		FString Tag;
	};
	void BuildSet();
	void Apply(const TSharedPtr<FJsonObject>& Frame);
	UStaticMeshComponent* AddMesh(const TSharedPtr<FJsonObject>& Object);
	UMaterialInstanceDynamic* MakeMaterial(const TSharedPtr<FJsonObject>& Spec);
	void SetGlow(UMaterialInstanceDynamic* Material, const FLinearColor& Color, float Strength);

	void Save(const FString& Path);

	UPROPERTY() FPostProcessSettings Grade;
	UPROPERTY() ACineCameraActor* Camera = nullptr;
	UPROPERTY() class USceneCaptureComponent2D* Capture = nullptr;
	UPROPERTY() class UTextureRenderTarget2D* Target = nullptr;
	UPROPERTY() TArray<UStaticMeshComponent*> Kept;
	UPROPERTY() TArray<UMaterialInstanceDynamic*> Leds;
	UPROPERTY() UMaterialInstanceDynamic* BeamMaterial = nullptr;

	TMap<FString, TArray<UStaticMeshComponent*>> Tagged;
	TArray<FLit> Lights;
	TArray<FString> FrameLines;
	TArray<FString> G1Bodies, LampLinks;
	TArray<UStaticMeshComponent*> LedMeshes;
	TArray<TPair<UMaterialInstanceDynamic*, float>> Screens;

	FString FilmDir, OutDir;
	int32 Start = 0, End = 0, Step = 1, Current = 0, Warmup = 90, Settle = 0;
	bool bDone = false;
};
