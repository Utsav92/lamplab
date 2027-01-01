#include "FilmDirector.h"

#include "CineCameraActor.h"
#include "CineCameraComponent.h"
#include "Components/DirectionalLightComponent.h"
#include "Components/ExponentialHeightFogComponent.h"
#include "Components/PointLightComponent.h"
#include "Components/RectLightComponent.h"
#include "Components/SpotLightComponent.h"
#include "Components/StaticMeshComponent.h"
#include "Dom/JsonObject.h"
#include "Engine/StaticMesh.h"
#include "Engine/Texture.h"
#include "Engine/World.h"
#include "HAL/FileManager.h"
#include "Kismet/GameplayStatics.h"
#include "Materials/MaterialInstanceDynamic.h"
#include "Misc/CommandLine.h"
#include "Misc/FileHelper.h"
#include "Misc/Parse.h"
#include "Serialization/JsonReader.h"
#include "Serialization/JsonSerializer.h"
#include "Components/SceneCaptureComponent2D.h"
#include "Engine/GameViewportClient.h"
#include "Engine/TextureRenderTarget2D.h"
#include "ImageCore.h"
#include "ImageUtils.h"
#include "UnrealClient.h"

namespace
{
	TSharedPtr<FJsonObject> ParseJson(const FString& Text)
	{
		TSharedPtr<FJsonObject> Object;
		FJsonSerializer::Deserialize(TJsonReaderFactory<>::Create(Text), Object);
		return Object;
	}
	TArray<double> Numbers(const TSharedPtr<FJsonObject>& Object, const TCHAR* Field)
	{
		TArray<double> Out;
		const TArray<TSharedPtr<FJsonValue>>* Values;
		if (Object->TryGetArrayField(Field, Values))
		{
			for (const TSharedPtr<FJsonValue>& V : *Values) { Out.Add(V->AsNumber()); }
		}
		return Out;
	}
	// The film is written in right-handed metres (z up); Unreal is left-handed centimetres.
	FVector Loc(double X, double Y, double Z) { return FVector(X * 100.0, -Y * 100.0, Z * 100.0); }
	FQuat Rot(double W, double X, double Y, double Z) { return FQuat(-X, Y, -Z, W).GetNormalized(); }
	FLinearColor Color(const TArray<double>& C) { return C.Num() >= 3 ? FLinearColor(C[0], C[1], C[2]) : FLinearColor::White; }
}

AFilmDirector::AFilmDirector()
{
	PrimaryActorTick.bCanEverTick = true;
}

void AFilmDirector::StartPlay()
{
	Super::StartPlay();
	FParse::Value(FCommandLine::Get(), TEXT("FilmDir="), FilmDir);
	FParse::Value(FCommandLine::Get(), TEXT("FilmOut="), OutDir);
	FParse::Value(FCommandLine::Get(), TEXT("Start="), Start);
	FParse::Value(FCommandLine::Get(), TEXT("End="), End);
	FParse::Value(FCommandLine::Get(), TEXT("Step="), Step);
	FParse::Value(FCommandLine::Get(), TEXT("Warmup="), Warmup);
	FFileHelper::LoadFileToStringArray(FrameLines, *(FilmDir / TEXT("frames.jsonl")));
	if (End <= 0 || End > FrameLines.Num()) { End = FrameLines.Num(); }
	Current = Start;
	BuildSet();
}

UMaterialInstanceDynamic* AFilmDirector::MakeMaterial(const TSharedPtr<FJsonObject>& Spec)
{
	const FString Master = Spec->GetStringField(TEXT("master"));
	UMaterialInterface* Base = LoadObject<UMaterialInterface>(nullptr, *FString::Printf(TEXT("/Game/Film/Materials/%s.%s"), *Master, *Master));
	if (!Base) { UE_LOG(LogTemp, Error, TEXT("FILM missing material %s"), *Master); return nullptr; }
	UMaterialInstanceDynamic* M = UMaterialInstanceDynamic::Create(Base, this);
	const TSharedPtr<FJsonObject>* Group;
	if (Spec->TryGetObjectField(TEXT("scalar"), Group))
	{
		for (const auto& Pair : (*Group)->Values) { M->SetScalarParameterValue(FName(*FString(Pair.Key)), Pair.Value->AsNumber()); }
	}
	if (Spec->TryGetObjectField(TEXT("vector"), Group))
	{
		for (const auto& Pair : (*Group)->Values)
		{
			const TArray<TSharedPtr<FJsonValue>>& V = Pair.Value->AsArray();
			M->SetVectorParameterValue(FName(*FString(Pair.Key)), FLinearColor(V[0]->AsNumber(), V[1]->AsNumber(), V[2]->AsNumber(), 1.f));
		}
	}
	if (Spec->TryGetObjectField(TEXT("texture"), Group))
	{
		for (const auto& Pair : (*Group)->Values)
		{
			UTexture* T = LoadObject<UTexture>(nullptr, *Pair.Value->AsString());
			if (T) { M->SetTextureParameterValue(FName(*FString(Pair.Key)), T); }
			else { UE_LOG(LogTemp, Error, TEXT("FILM missing texture %s"), *Pair.Value->AsString()); }
		}
	}
	return M;
}

UStaticMeshComponent* AFilmDirector::AddMesh(const TSharedPtr<FJsonObject>& O)
{
	const FString Path = O->GetStringField(TEXT("mesh"));
	UStaticMesh* Mesh = LoadObject<UStaticMesh>(nullptr, *Path);
	if (!Mesh) { UE_LOG(LogTemp, Error, TEXT("FILM missing mesh %s"), *Path); return nullptr; }
	UStaticMeshComponent* C = NewObject<UStaticMeshComponent>(this);
	C->SetMobility(EComponentMobility::Movable);
	C->SetStaticMesh(Mesh);
	C->SetCollisionEnabled(ECollisionEnabled::NoCollision);
	const TArray<double> L = Numbers(O, TEXT("loc")), S = Numbers(O, TEXT("scale")), R = Numbers(O, TEXT("rot"));
	const FVector Where = L.Num() == 3 ? Loc(L[0], L[1], L[2]) : FVector::ZeroVector;
	// rot = [pitch, yaw, roll] in degrees, yaw counter-clockwise seen from above (film coordinates)
	const FRotator Turn = R.Num() == 3 ? FRotator(R[0], -R[1], R[2]) : FRotator::ZeroRotator;
	C->SetWorldLocationAndRotation(Where, Turn);
	if (S.Num() == 3) { C->SetWorldScale3D(FVector(S[0], S[1], S[2])); }
	bool bShadow = true;
	O->TryGetBoolField(TEXT("shadow"), bShadow);
	C->SetCastShadow(bShadow);
	const TSharedPtr<FJsonObject>* Spec;
	if (O->TryGetObjectField(TEXT("mat"), Spec))
	{
		if (UMaterialInstanceDynamic* M = MakeMaterial(*Spec))
		{
			for (int32 I = 0; I < FMath::Max(1, C->GetNumMaterials()); ++I) { C->SetMaterial(I, M); }
		}
	}
	C->RegisterComponent();
	Kept.Add(C);
	FString Tag;
	if (O->TryGetStringField(TEXT("tag"), Tag)) { Tagged.FindOrAdd(Tag).Add(C); }
	return C;
}

void AFilmDirector::BuildSet()
{
	UWorld* World = GetWorld();
	SetActorHiddenInGame(false);   // game modes are hidden by default, which would hide the whole set
	FString Text;
	FFileHelper::LoadFileToString(Text, *(FilmDir / TEXT("scene.json")));
	const TSharedPtr<FJsonObject> Scene = ParseJson(Text);
	if (!Scene) { UE_LOG(LogTemp, Fatal, TEXT("FILM cannot read scene.json in %s"), *FilmDir); }

	for (const TSharedPtr<FJsonValue>& V : Scene->GetArrayField(TEXT("g1_bodies"))) { G1Bodies.Add(V->AsString()); }
	for (const TSharedPtr<FJsonValue>& V : Scene->GetArrayField(TEXT("lamp_links"))) { LampLinks.Add(V->AsString()); }
	for (const TSharedPtr<FJsonValue>& V : Scene->GetArrayField(TEXT("objects"))) { AddMesh(V->AsObject()); }

	// the 32 LEDs of the ring
	for (const TSharedPtr<FJsonValue>& V : Scene->GetArrayField(TEXT("leds")))
	{
		UStaticMeshComponent* C = AddMesh(V->AsObject());
		LedMeshes.Add(C);
		Leds.Add(C ? Cast<UMaterialInstanceDynamic>(C->GetMaterial(0)) : nullptr);
	}

	for (const TSharedPtr<FJsonValue>& V : Scene->GetArrayField(TEXT("lights")))
	{
		const TSharedPtr<FJsonObject> O = V->AsObject();
		const FString Type = O->GetStringField(TEXT("type"));
		ULocalLightComponent* L = nullptr;
		if (Type == TEXT("spot"))
		{
			USpotLightComponent* S = NewObject<USpotLightComponent>(this);
			S->SetOuterConeAngle(O->GetNumberField(TEXT("outer")));
			S->SetInnerConeAngle(O->GetNumberField(TEXT("outer")) * 0.55);
			L = S;
		}
		else if (Type == TEXT("rect"))
		{
			URectLightComponent* R = NewObject<URectLightComponent>(this);
			R->SetSourceWidth(O->GetNumberField(TEXT("width")) * 100.0);
			R->SetSourceHeight(O->GetNumberField(TEXT("height")) * 100.0);
			L = R;
		}
		else
		{
			L = NewObject<UPointLightComponent>(this);
		}
		L->SetMobility(EComponentMobility::Movable);
		L->IntensityUnits = ELightUnits::Candelas;
		const float Intensity = O->GetNumberField(TEXT("intensity"));
		L->SetIntensity(Intensity);
		L->SetLightColor(Color(Numbers(O, TEXT("color"))));
		L->SetAttenuationRadius(O->GetNumberField(TEXT("radius")) * 100.0);
		bool bShadow = false;
		O->TryGetBoolField(TEXT("shadow"), bShadow);
		L->SetCastShadows(bShadow);
		double Fog = 0.3;
		O->TryGetNumberField(TEXT("fog"), Fog);
		L->SetVolumetricScatteringIntensity(Fog);
		const TArray<double> P = Numbers(O, TEXT("loc")), R = Numbers(O, TEXT("rot"));
		L->SetWorldLocation(Loc(P[0], P[1], P[2]));
		if (R.Num() == 3) { L->SetWorldRotation(FRotator(R[0], -R[1], R[2])); }
		L->RegisterComponent();
		FString Tag;
		O->TryGetStringField(TEXT("tag"), Tag);
		Lights.Add({ L, Intensity, Tag });
	}

	// atmosphere and grade
	UExponentialHeightFogComponent* Fog = NewObject<UExponentialHeightFogComponent>(this);
	Fog->SetWorldLocation(FVector(0, 0, 0));
	Fog->RegisterComponent();
	Fog->SetFogDensity(0.012f);
	Fog->SetFogHeightFalloff(0.01f);
	Fog->SetVolumetricFog(true);
	Fog->SetVolumetricFogExtinctionScale(1.2f);
	Fog->SetFogInscatteringColor(FLinearColor(0.0f, 0.0f, 0.0f));

	FPostProcessSettings& P = Grade;
	const TSharedPtr<FJsonObject> Wanted = Scene->GetObjectField(TEXT("post"));
	float Exposure = Wanted->GetNumberField(TEXT("exposure"));
	FParse::Value(FCommandLine::Get(), TEXT("Exposure="), Exposure);
	P.bOverride_AutoExposureMethod = true; P.AutoExposureMethod = AEM_Manual;
	P.bOverride_AutoExposureApplyPhysicalCameraExposure = true; P.AutoExposureApplyPhysicalCameraExposure = false;
	P.bOverride_AutoExposureBias = true; P.AutoExposureBias = Exposure;
	P.bOverride_BloomIntensity = true; P.BloomIntensity = Wanted->GetNumberField(TEXT("bloom"));
	P.bOverride_VignetteIntensity = true; P.VignetteIntensity = 0.45f;
	P.bOverride_SceneFringeIntensity = true; P.SceneFringeIntensity = 0.35f;
	P.bOverride_FilmGrainIntensity = true; P.FilmGrainIntensity = 0.12f;
	P.bOverride_MotionBlurAmount = true; P.MotionBlurAmount = 0.35f;
	P.bOverride_LumenSceneDetail = true; P.LumenSceneDetail = 2.f;
	P.bOverride_LumenFinalGatherQuality = true; P.LumenFinalGatherQuality = 2.f;
	P.bOverride_LumenReflectionQuality = true; P.LumenReflectionQuality = 2.f;
	P.bOverride_AmbientOcclusionIntensity = true; P.AmbientOcclusionIntensity = 0.6f;

	Camera = World->SpawnActor<ACineCameraActor>();
	UCineCameraComponent* Cine = Camera->GetCineCameraComponent();
	Cine->Filmback.SensorWidth = 36.f;
	Cine->Filmback.SensorHeight = 20.25f;
	Cine->FocusSettings.FocusMethod = ECameraFocusMethod::Manual;
	Cine->bConstrainAspectRatio = false;
	if (APlayerController* PC = UGameplayStatics::GetPlayerController(World, 0))
	{
		PC->SetViewTarget(Camera);
		PC->bAutoManageActiveCameraTarget = false;
	}
	Target = NewObject<UTextureRenderTarget2D>(this);
	Target->RenderTargetFormat = RTF_RGBA8_SRGB;
	Target->InitAutoFormat(1920, 1080);
	Target->UpdateResourceImmediate(true);
	Capture = NewObject<USceneCaptureComponent2D>(this);
	Capture->TextureTarget = Target;
	Capture->CaptureSource = ESceneCaptureSource::SCS_FinalColorLDR;
	Capture->bCaptureEveryFrame = false;
	Capture->bCaptureOnMovement = false;
	Capture->bAlwaysPersistRenderingState = true;
	Capture->ShowFlags.SetTemporalAA(true);
	Capture->ShowFlags.SetAntiAliasing(true);
	Capture->ShowFlags.SetMotionBlur(true);
	Capture->ShowFlags.SetFog(true);
	Capture->ShowFlags.SetVolumetricFog(true);
	Capture->ShowFlags.SetLumenGlobalIllumination(true);
	Capture->ShowFlags.SetLumenReflections(true);
	Capture->ShowFlags.SetScreenSpaceReflections(true);
	Capture->ShowFlags.SetBloom(true);
	Capture->ShowFlags.SetDepthOfField(true);
	Capture->RegisterComponent();
	if (UGameViewportClient* Viewport = World->GetGameViewport()) { Viewport->bDisableWorldRendering = true; }
	UE_LOG(LogTemp, Display, TEXT("FILM set built: %d meshes, %d lights, %d frames"), Kept.Num(), Lights.Num(), FrameLines.Num());
}

void AFilmDirector::SetGlow(UMaterialInstanceDynamic* Material, const FLinearColor& C, float Strength)
{
	if (!Material) { return; }
	Material->SetVectorParameterValue(TEXT("Color"), C);
	Material->SetScalarParameterValue(TEXT("Strength"), Strength);
}

void AFilmDirector::Apply(const TSharedPtr<FJsonObject>& Frame)
{
	// robot and lamp
	const auto Pose = [this](const TArray<TSharedPtr<FJsonValue>>& Poses, const TArray<FString>& Names, const TCHAR* Prefix)
	{
		for (int32 I = 0; I < Poses.Num() && I < Names.Num(); ++I)
		{
			const TArray<TSharedPtr<FJsonValue>>& V = Poses[I]->AsArray();
			const FVector Where = Loc(V[0]->AsNumber(), V[1]->AsNumber(), V[2]->AsNumber());
			const FQuat Turn = Rot(V[3]->AsNumber(), V[4]->AsNumber(), V[5]->AsNumber(), V[6]->AsNumber());
			if (TArray<UStaticMeshComponent*>* Parts = Tagged.Find(Prefix + Names[I]))
			{
				for (UStaticMeshComponent* C : *Parts) { C->SetWorldLocationAndRotation(Where, Turn); }
			}
		}
	};
	Pose(Frame->GetArrayField(TEXT("g1")), G1Bodies, TEXT("g1:"));
	Pose(Frame->GetArrayField(TEXT("lamp")), LampLinks, TEXT("lamp:"));

	// camera
	const TArray<double> C = Numbers(Frame, TEXT("cam"));
	const FVector From = Loc(C[0], C[1], C[2]), To = Loc(C[3], C[4], C[5]);
	FRotator Aim = (To - From).Rotation();
	Aim.Roll = C.Num() > 8 ? C[8] : 0.0;   // tilted frames
	Camera->SetActorLocationAndRotation(From, Aim);
	UCineCameraComponent* Cine = Camera->GetCineCameraComponent();
	Cine->SetCurrentFocalLength(18.f / FMath::Tan(FMath::DegreesToRadians(C[6]) / 2.f));
	Cine->SetCurrentAperture(C[7]);
	Cine->FocusSettings.ManualFocusDistance = FVector::Distance(From, To);
	if (Frame->GetNumberField(TEXT("cut")) > 0.5)
	{
		if (APlayerController* PC = UGameplayStatics::GetPlayerController(GetWorld(), 0))
		{
			if (PC->PlayerCameraManager) { PC->PlayerCameraManager->SetGameCameraCutThisFrame(); }
		}
	}

	// the ring: 32 LEDs, the light it throws and the beam in the haze
	const double Level = Frame->GetNumberField(TEXT("level"));
	const TArray<double> Beam = Numbers(Frame, TEXT("beam"));
	const FVector Origin = Loc(Beam[0], Beam[1], Beam[2]);
	const FVector Axis = FVector(Beam[3], -Beam[4], Beam[5]).GetSafeNormal();
	FVector Side = FVector::CrossProduct(Axis, FVector::UpVector).GetSafeNormal();
	if (Side.IsNearlyZero()) { Side = FVector::RightVector; }
	const FVector Up = FVector::CrossProduct(Side, Axis);
	FLinearColor Mean(0, 0, 0);
	const TArray<TSharedPtr<FJsonValue>>& Rgb = Frame->GetArrayField(TEXT("rgb"));
	for (int32 I = 0; I < Rgb.Num(); ++I)
	{
		const FLinearColor Pixel = FLinearColor::FromSRGBColor(FColor::FromHex(Rgb[I]->AsString()));
		Mean += Pixel / Rgb.Num();
		if (LedMeshes.IsValidIndex(I) && LedMeshes[I])
		{
			const float A = 2.f * PI * I / 32.f;
			LedMeshes[I]->SetWorldLocation(Origin + Axis * 0.6 + (Side * FMath::Cos(A) + Up * FMath::Sin(A)) * 4.1);
			SetGlow(Leds[I], Pixel, 3.f + 14.f * Level);
		}
	}
	const float Peak = FMath::Max3(Mean.R, Mean.G, Mean.B);
	const FLinearColor Hue = Peak > 0.001f ? Mean / Peak : FLinearColor::Black;
	const float Power = Level * FMath::Min(1.f, Peak * 2.f);

	const TSharedPtr<FJsonObject> Fx = Frame->GetObjectField(TEXT("fx"));
	const double Ambient = Fx->GetNumberField(TEXT("ambient"));
	const double Alarm = Fx->GetNumberField(TEXT("alarm"));
	const double Floor = Fx->GetNumberField(TEXT("floor"));
	double Dance = 0.0;
	Fx->TryGetNumberField(TEXT("dance"), Dance);
	const double Time = Current / 25.0;

	for (const FLit& L : Lights)
	{
		float K = 1.f;
		if (L.Tag == TEXT("room")) { K = Ambient; }
		else if (L.Tag == TEXT("floor")) { K = Floor; }
		else if (L.Tag == TEXT("alarm")) { K = Alarm * (FMath::Sin(Time * 9.0) > 0 ? 1.f : 0.08f); }
		else if (L.Tag == TEXT("ring") || L.Tag == TEXT("ringfill"))
		{
			K = Power;
			L.Light->SetLightColor(Hue);
			L.Light->SetWorldLocationAndRotation(Origin + Axis * (L.Tag == TEXT("ring") ? 2.5 : 6.0), Axis.Rotation());
		}
		else if (L.Tag.StartsWith(TEXT("disco")))
		{
			K = Dance;
			const int32 I = FCString::Atoi(*L.Tag.RightChop(5));
			L.Light->SetLightColor(FLinearColor::MakeFromHSV8((uint8)(Time * 90 + I * 64), 230, 255));
			const float A = Time * 2.1f + I * PI / 2.f;
			L.Light->SetWorldRotation(FRotator(-62.f + 16.f * FMath::Sin(A * 1.3f), FMath::RadiansToDegrees(A), 0));
		}
		L.Light->SetIntensity(L.Intensity * K);
	}

	// stool, holograms, screens
	const auto Show = [this](const FString& Tag, bool bShow)
	{
		if (TArray<UStaticMeshComponent*>* Parts = Tagged.Find(Tag))
		{
			for (UStaticMeshComponent* Part : *Parts) { Part->SetVisibility(bShow); }
		}
	};
	Show(TEXT("stool"), Fx->GetNumberField(TEXT("stool")) > 0.5);
	const TSharedPtr<FJsonObject> Panels = Frame->GetObjectField(TEXT("panels"));
	for (auto& Pair : Tagged)
	{
		if (!Pair.Key.StartsWith(TEXT("panel:"))) { continue; }
		double Alpha = 0.0;
		Panels->TryGetNumberField(Pair.Key.RightChop(6), Alpha);
		for (UStaticMeshComponent* Part : Pair.Value)
		{
			Part->SetVisibility(Alpha > 0.0);
			if (UMaterialInstanceDynamic* M = Cast<UMaterialInstanceDynamic>(Part->GetMaterial(0)))
			{
				M->SetScalarParameterValue(TEXT("Opacity"), Alpha);
			}
		}
	}
	if (TArray<UStaticMeshComponent*>* Neon = Tagged.Find(TEXT("neon")))
	{
		for (int32 I = 0; I < Neon->Num(); ++I)
		{
			if (UMaterialInstanceDynamic* M = Cast<UMaterialInstanceDynamic>((*Neon)[I]->GetMaterial(0)))
			{
				FLinearColor N = I % 2 ? FLinearColor(1.f, 0.08f, 0.55f) : FLinearColor(0.03f, 0.55f, 1.f);
				if (Alarm > 0.5) { N = FLinearColor(1.f, 0.02f, 0.01f); }
				SetGlow(M, N, 2.f + 5.f * (0.35f + Dance * FMath::Abs(FMath::Sin(Time * 6.7 + I))));
			}
		}
	}
	// flying traffic outside the window
	if (TArray<UStaticMeshComponent*>* Cars = Tagged.Find(TEXT("traffic")))
	{
		for (int32 I = 0; I < Cars->Num(); ++I)
		{
			const double Speed = 0.7 + (I % 5) * 0.35, Dir = I % 2 ? 1.0 : -1.0;
			const double X = FMath::Fmod(I * 2.37 + Time * Speed, 16.0) - 8.0;
			(*Cars)[I]->SetWorldLocation(Loc(X * Dir, 5.0 + (I % 4) * 0.9, 0.9 + (I * 7 % 11) * 0.2));
		}
	}
}

void AFilmDirector::Save(const FString& Path)
{
	TArray<FColor> Pixels;
	FTextureRenderTargetResource* Resource = Target->GameThread_GetRenderTargetResource();
	if (!Resource || !Resource->ReadPixels(Pixels)) { UE_LOG(LogTemp, Error, TEXT("FILM cannot read frame")); return; }
	for (FColor& Pixel : Pixels) { Pixel.A = 255; }
	FImageUtils::SaveImageByExtension(*Path, FImageView(Pixels.GetData(), Target->SizeX, Target->SizeY, EGammaSpace::sRGB));
}

void AFilmDirector::Tick(float DeltaSeconds)
{
	Super::Tick(DeltaSeconds);
	if (bDone || FrameLines.Num() == 0 || !Camera) { return; }
	const bool bWarming = Warmup > 0;
	const int32 Index = FMath::Clamp(Current, 0, FrameLines.Num() - 1);
	const TSharedPtr<FJsonObject> Frame = ParseJson(FrameLines[Index]);
	if (Frame) { Apply(Frame); }
	// the frame is rendered off screen into our own target, warm-up and settling frames included
	FMinimalViewInfo View;
	Camera->GetCineCameraComponent()->GetCameraView(DeltaSeconds, View);
	Capture->SetWorldLocationAndRotation(View.Location, View.Rotation);
	Capture->FOVAngle = View.FOV;
	FPostProcessSettings Look = Grade;
	Look.bOverride_DepthOfFieldFstop = true; Look.DepthOfFieldFstop = View.PostProcessSettings.DepthOfFieldFstop;
	Look.bOverride_DepthOfFieldFocalDistance = true; Look.DepthOfFieldFocalDistance = View.PostProcessSettings.DepthOfFieldFocalDistance;
	Look.bOverride_DepthOfFieldSensorWidth = true; Look.DepthOfFieldSensorWidth = View.PostProcessSettings.DepthOfFieldSensorWidth;
	Capture->PostProcessSettings = Look;
	Capture->PostProcessBlendWeight = 1.f;
	Capture->bCameraCutThisFrame = Frame.IsValid() && Frame->GetNumberField(TEXT("cut")) > 0.5;
	Capture->CaptureScene();
	if (bWarming) { --Warmup; return; }
	// when frames are skipped (stills), let the lighting settle on each one first
	if (Step > 1 && Settle++ < 40) { return; }
	Settle = 0;
	Save(OutDir / FString::Printf(TEXT("f%05d.png"), Current));
	Current += Step;
	if (Current >= End)
	{
		bDone = true;
		FTimerHandle Handle;
		GetWorldTimerManager().SetTimer(Handle, []() { FPlatformMisc::RequestExit(false); }, 1.5f, false);
	}
}
