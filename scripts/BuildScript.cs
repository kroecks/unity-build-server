// Installed by Unity Build Server before each build. Do not commit; the build
// writes this into Assets/Editor/ fresh every run (after git clean), so it's
// always present and always current regardless of what's in the repo.
#if UNITY_EDITOR
using System;
using System.IO;
using System.Linq;
using UnityEditor;
using UnityEditor.Build;
using UnityEditor.Build.Reporting;
using UnityEngine;

public static class BuildScript
{
    /// <summary>
    /// iOS player build → Xcode project. UBS_IOS_SDK=simulator builds for the
    /// iOS Simulator SDK instead of devices (set by the server when every
    /// target is a simulator); anything else is a device build. Set
    /// explicitly every time, so one kind of build never leaks into the next.
    ///   UBS_IOS_SIM_ARCH   simulator architecture: arm64 (Apple silicon,
    ///                      default), x86_64, or universal — Unity versions
    ///                      without the setting keep their own default.
    /// </summary>
    public static void PerformiOSBuild()
    {
        bool sim = Env("UBS_IOS_SDK") == "simulator";
        PlayerSettings.iOS.sdkVersion = sim ? iOSSdkVersion.SimulatorSDK : iOSSdkVersion.DeviceSDK;
        if (sim) SetSimulatorArch(Env("UBS_IOS_SIM_ARCH"));
        ApplyBuildNumber();
        Debug.Log($"[BuildScript] iOS build for the {(sim ? "Simulator" : "device")} SDK");
        string outPath = GetArg("-customBuildPath") ?? "xcode-out";
        var opts = new BuildPlayerOptions {
            scenes = EnabledScenes(), locationPathName = outPath,
            target = BuildTarget.iOS, options = BuildOptions.None,
        };
        var report = BuildPipeline.BuildPlayer(opts);
        if (report.summary.result != BuildResult.Succeeded)
            EditorApplication.Exit(1);
        WritePlayerInfo(PlayerSettings.iOS.buildNumber);
        Debug.Log($"Build succeeded: {report.summary.totalSize} bytes at {outPath}");
    }

    /// <summary>
    /// Android / Quest player build. Unity emits the .apk/.aab directly (no
    /// second toolchain). Driven by env from the build server:
    ///   UBS_ANDROID_AAB      "1" = App Bundle (.aab, Play Store), else .apk
    ///   UBS_KEYSTORE_PATH    release keystore; blank = Unity debug keystore
    ///   UBS_KEYSTORE_ALIAS, UBS_KEYSTORE_PASS, UBS_KEY_ALIAS_PASS
    ///   UBS_BUNDLE_ID        expected package name (warned on mismatch only)
    ///   UBS_ANDROID_SYMBOLS  public (default) | debugging | off — the
    ///                        *.symbols.zip Unity writes next to the player,
    ///                        for Play Console / Meta / crash reporters
    /// Passwords are set in memory only: Unity never serializes keystore/alias
    /// passwords into ProjectSettings, and the build server resets the tree
    /// every run, so nothing leaks into git.
    /// </summary>
    public static void PerformAndroidBuild()
    {
        try
        {
            bool aab = Env("UBS_ANDROID_AAB") == "1";
            string ext = aab ? ".aab" : ".apk";
            string outPath = GetArg("-customBuildPath") ?? Path.Combine("android-out", "app" + ext);
            if (!outPath.EndsWith(ext, StringComparison.OrdinalIgnoreCase))
                outPath = Path.ChangeExtension(outPath, ext);
            var dir = Path.GetDirectoryName(Path.GetFullPath(outPath));
            if (!string.IsNullOrEmpty(dir)) Directory.CreateDirectory(dir);

            EditorUserBuildSettings.buildAppBundle = aab;
            EditorUserBuildSettings.exportAsGoogleAndroidProject = false;  // want the binary, not a Gradle project
            ConfigureAndroidSigning(aab);
            ConfigureAndroidSymbols(Env("UBS_ANDROID_SYMBOLS"));
            ApplyBuildNumber();

            var expected = Env("UBS_BUNDLE_ID");
            var actual = PlayerSettings.GetApplicationIdentifier(NamedBuildTarget.Android);
            if (!string.IsNullOrEmpty(expected) && expected != actual)
                Debug.LogWarning($"[BuildScript] Package name in Player Settings is '{actual}' but the "
                    + $"build server project says '{expected}'. Install works, but launch/logs "
                    + "target the server's value — make them match.");

            Debug.Log($"[BuildScript] Android build → {outPath} ({(aab ? "AAB" : "APK")}), "
                + $"version {PlayerSettings.bundleVersion} ({PlayerSettings.Android.bundleVersionCode}), "
                + $"package {actual}, backend {PlayerSettings.GetScriptingBackend(NamedBuildTarget.Android)}, "
                + $"arch {PlayerSettings.Android.targetArchitectures}");

            var opts = new BuildPlayerOptions {
                scenes = EnabledScenes(), locationPathName = outPath,
                target = BuildTarget.Android, targetGroup = BuildTargetGroup.Android,
                options = BuildOptions.None,
            };
            var report = BuildPipeline.BuildPlayer(opts);
            if (report.summary.result != BuildResult.Succeeded)
            {
                Debug.LogError($"[BuildScript] Android build {report.summary.result} "
                    + $"({report.summary.totalErrors} error(s)).");
                EditorApplication.Exit(1);
                return;
            }
            WritePlayerInfo(PlayerSettings.Android.bundleVersionCode.ToString());
            Debug.Log($"Build succeeded: {report.summary.totalSize} bytes at {outPath}");
        }
        catch (Exception e)
        {
            Debug.LogError($"[BuildScript] PerformAndroidBuild FAILED: {e}");
            EditorApplication.Exit(1);
        }
    }

    /// <summary>
    /// Windows 64-bit player, IL2CPP. Unity builds this only on a Windows
    /// editor (IL2CPP compiles the generated C++ with Visual Studio's MSVC).
    /// -customBuildPath is the player FOLDER; the exe is named after the
    /// game's product name. The build server zips the folder afterwards,
    /// leaving out IL2CPP's *_DoNotShip / *_ButDontShipItWithYourGame folders.
    /// The scripting backend is set to IL2CPP for Standalone every time, so a
    /// project left on Mono can't slip out as a Mono build.
    /// </summary>
    public static void PerformWindowsBuild()
    {
        try
        {
            string dir = GetArg("-customBuildPath") ?? "windows-out";
            Directory.CreateDirectory(dir);
            string exe = Path.Combine(dir, SafeFileName(PlayerSettings.productName) + ".exe");

            PlayerSettings.SetScriptingBackend(NamedBuildTarget.Standalone, ScriptingImplementation.IL2CPP);
            Debug.Log($"[BuildScript] Windows build → {exe}, version {PlayerSettings.bundleVersion}, "
                + $"backend {PlayerSettings.GetScriptingBackend(NamedBuildTarget.Standalone)}");

            var opts = new BuildPlayerOptions {
                scenes = EnabledScenes(), locationPathName = exe,
                target = BuildTarget.StandaloneWindows64, targetGroup = BuildTargetGroup.Standalone,
                options = BuildOptions.None,
            };
            var report = BuildPipeline.BuildPlayer(opts);
            if (report.summary.result != BuildResult.Succeeded)
            {
                Debug.LogError($"[BuildScript] Windows build {report.summary.result} "
                    + $"({report.summary.totalErrors} error(s)).");
                EditorApplication.Exit(1);
                return;
            }
            Debug.Log($"Build succeeded: {report.summary.totalSize} bytes at {exe}");
        }
        catch (Exception e)
        {
            Debug.LogError($"[BuildScript] PerformWindowsBuild FAILED: {e}");
            EditorApplication.Exit(1);
        }
    }

    private static string SafeFileName(string name)
    {
        var bad = Path.GetInvalidFileNameChars();
        var s = new string((name ?? "").Select(c => bad.Contains(c) ? '_' : c).ToArray()).Trim(' ', '.');
        return s.Length > 0 ? s : "Game";
    }

    /// <summary>
    /// Stamp the server-assigned build number (UBS_BUILD_NUMBER) into
    /// PlayerSettings right before the player build: Android bundleVersionCode
    /// (the manifest versionCode stores and Meta check) and iOS buildNumber.
    /// Done here, in the same Unity process as BuildPlayer, so it applies on
    /// every build — not only when the project added CIBuild.StampVersion as
    /// a pre-build step. Empty = leave the project's own value.
    /// </summary>
    private static void ApplyBuildNumber()
    {
        var raw = Env("UBS_BUILD_NUMBER");
        if (raw.Length == 0)
        {
            Debug.Log("[BuildScript] UBS_BUILD_NUMBER empty; keeping the project's build number "
                + $"(Android {PlayerSettings.Android.bundleVersionCode}, iOS {PlayerSettings.iOS.buildNumber}).");
            return;
        }
        if (!int.TryParse(raw, out var code) || code < 1)
            throw new Exception($"UBS_BUILD_NUMBER '{raw}' is not a positive integer.");
        int before = PlayerSettings.Android.bundleVersionCode;
        PlayerSettings.Android.bundleVersionCode = code;
        PlayerSettings.iOS.buildNumber = raw;
        Debug.Log($"[BuildScript] Build number {raw} applied "
            + $"(Android bundleVersionCode was {before}, version {PlayerSettings.bundleVersion}).");
    }

    /// <summary>
    /// Record what the player was actually built with, so the server shows the
    /// real versionCode / build number rather than the one it asked for.
    /// UBS_PLAYER_INFO is the path build.py reads back into build-info.json.
    /// </summary>
    private static void WritePlayerInfo(string buildNumber)
    {
        var path = Env("UBS_PLAYER_INFO");
        if (path.Length == 0) return;
        try
        {
            string Esc(string v) => (v ?? "").Replace("\\", "\\\\").Replace("\"", "\\\"");
            File.WriteAllText(path, "{\"version\": \"" + Esc(PlayerSettings.bundleVersion)
                + "\", \"build_number\": \"" + Esc(buildNumber) + "\"}\n");
        }
        catch (Exception e)
        {
            Debug.LogWarning($"[BuildScript] Could not write {path}: {e.Message}");
        }
    }

    private static void ConfigureAndroidSigning(bool aab)
    {
        var ks = Env("UBS_KEYSTORE_PATH");
        if (string.IsNullOrEmpty(ks))
        {
            PlayerSettings.Android.useCustomKeystore = false;
            Debug.Log("[BuildScript] Signing with the Unity DEBUG keystore.");
            if (aab)
                Debug.LogWarning("[BuildScript] Debug-signed AAB: Google Play will reject this. "
                    + "Set a keystore on the project for Play uploads.");
            return;
        }
        if (!File.Exists(ks)) throw new Exception($"Keystore not found: {ks}");
        var alias = Env("UBS_KEYSTORE_ALIAS");
        var storePass = Env("UBS_KEYSTORE_PASS");
        var keyPass = Env("UBS_KEY_ALIAS_PASS");
        if (string.IsNullOrEmpty(alias)) throw new Exception("Keystore set but UBS_KEYSTORE_ALIAS is empty.");
        if (string.IsNullOrEmpty(storePass)) throw new Exception("Keystore set but no keystore password.");
        if (string.IsNullOrEmpty(keyPass)) keyPass = storePass;

        PlayerSettings.Android.useCustomKeystore = true;
        PlayerSettings.Android.keystoreName = ks;
        PlayerSettings.Android.keystorePass = storePass;
        PlayerSettings.Android.keyaliasName = alias;
        PlayerSettings.Android.keyaliasPass = keyPass;
        Debug.Log($"[BuildScript] Signing with keystore {Path.GetFileName(ks)}, alias '{alias}'.");
    }

    /// <summary>
    /// Have Unity write the native debug symbols zip next to the .apk/.aab.
    /// The API moved between Unity versions, so each one is tried by
    /// reflection and the first that exists wins:
    ///   Unity 6+:      UnityEditor.Android.UserBuildSettings.DebugSymbols.level / .format
    ///   2021.1 – 2023: EditorUserBuildSettings.androidCreateSymbols (enum)
    ///   2019 – 2020:   EditorUserBuildSettings.androidCreateSymbolsZip (bool)
    /// </summary>
    private static void ConfigureAndroidSymbols(string mode)
    {
        var want = string.IsNullOrEmpty(mode) ? "public" : mode.ToLowerInvariant();
        bool on = want != "off";
        // Enum member names differ: Public / Debugging / Disabled (2021+),
        // SymbolTable / Full / None (Unity 6 DebugSymbolLevel).
        string[] names = want == "off" ? new[] { "None", "Disabled" }
            : want == "debugging" ? new[] { "Full", "Debugging" } : new[] { "SymbolTable", "Public" };
        const System.Reflection.BindingFlags F = System.Reflection.BindingFlags.Public | System.Reflection.BindingFlags.Static;
        try
        {
            var u6 = Type.GetType("UnityEditor.Android.UserBuildSettings+DebugSymbols, UnityEditor.Android.Extensions");
            var lvl = u6?.GetProperty("level", F);
            if (lvl != null && lvl.CanWrite && TrySetEnum(lvl, names))
            {
                var fmt = u6.GetProperty("format", F);
                if (fmt != null && fmt.CanWrite && fmt.PropertyType.IsEnum && on)
                {
                    // Flags enum: ask for the separate zip (keep whatever else is set).
                    var cur = Convert.ToInt64(fmt.GetValue(null));
                    if (Enum.GetNames(fmt.PropertyType).Contains("Zip"))
                    {
                        var zip = Convert.ToInt64(Enum.Parse(fmt.PropertyType, "Zip"));
                        fmt.SetValue(null, Enum.ToObject(fmt.PropertyType, cur | zip));
                    }
                }
                Debug.Log($"[BuildScript] Android debug symbols: {lvl.GetValue(null)} (Unity 6 API)");
                return;
            }
            var mid = typeof(EditorUserBuildSettings).GetProperty("androidCreateSymbols", F);
            if (mid != null && mid.CanWrite && TrySetEnum(mid, names))
            {
                Debug.Log($"[BuildScript] Android debug symbols: {mid.GetValue(null)}");
                return;
            }
            var old = typeof(EditorUserBuildSettings).GetProperty("androidCreateSymbolsZip", F);
            if (old != null && old.CanWrite)
            {
                old.SetValue(null, on);
                Debug.Log($"[BuildScript] Android debug symbols zip: {(on ? "on" : "off")}");
                return;
            }
            Debug.Log("[BuildScript] This Unity version has no Android symbols setting; skipped.");
        }
        catch (Exception e)
        {
            Debug.LogWarning($"[BuildScript] Could not set Android debug symbols: {e.Message}");
        }
    }

    private static bool TrySetEnum(System.Reflection.PropertyInfo prop, string[] names)
    {
        if (!prop.PropertyType.IsEnum) return false;
        var have = Enum.GetNames(prop.PropertyType);
        foreach (var n in names)
            if (have.Contains(n)) { prop.SetValue(null, Enum.Parse(prop.PropertyType, n)); return true; }
        return false;
    }

    // PlayerSettings.iOS.simulatorSdkArchitecture exists only in newer Unity
    // versions, so it's set by reflection: a missing property is just skipped.
    private static void SetSimulatorArch(string arch)
    {
        var want = (arch ?? "").Trim().ToLowerInvariant();
        if (want == "") want = "arm64";
        var prop = typeof(PlayerSettings.iOS).GetProperty("simulatorSdkArchitecture",
            System.Reflection.BindingFlags.Public | System.Reflection.BindingFlags.Static);
        if (prop == null || !prop.CanWrite || !prop.PropertyType.IsEnum)
        {
            Debug.Log("[BuildScript] This Unity version has no simulator architecture setting; using its default.");
            return;
        }
        foreach (var name in Enum.GetNames(prop.PropertyType))
        {
            var n = name.ToLowerInvariant().Replace("_", "");
            if (n == want.Replace("_", "") || (want == "universal" && n == "universal"))
            {
                prop.SetValue(null, Enum.Parse(prop.PropertyType, name));
                Debug.Log($"[BuildScript] Simulator architecture: {name}");
                return;
            }
        }
        Debug.LogWarning($"[BuildScript] Unknown simulator architecture '{arch}' "
            + $"(have: {string.Join(", ", Enum.GetNames(prop.PropertyType))}); using the project's setting.");
    }

    private static string[] EnabledScenes()
    {
        var scenes = EditorBuildSettings.scenes.Where(s => s.enabled).Select(s => s.path).ToArray();
        if (scenes.Length == 0) throw new Exception("No enabled scenes in Build Settings.");
        return scenes;
    }

    private static string Env(string name) => (Environment.GetEnvironmentVariable(name) ?? "").Trim();

    private static string GetArg(string name)
    {
        var args = Environment.GetCommandLineArgs();
        for (int i = 0; i < args.Length - 1; i++) if (args[i] == name) return args[i + 1];
        return null;
    }
}
#endif