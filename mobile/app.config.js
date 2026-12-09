const isWindows = process.platform === "win32";

module.exports = ({ config }) => ({
  ...config,
  plugins: [
    ...(config.plugins ?? []),
    "expo-notifications",
    "expo-video",
    ["expo-build-properties", { android: isWindows ? { cmakeVersion: "3.31.6" } : {} }],
  ],
  extra: {
    ...config.extra,
    eas: {
      ...config.extra?.eas,
      ...(process.env.EXPO_PUBLIC_EAS_PROJECT_ID ? { projectId: process.env.EXPO_PUBLIC_EAS_PROJECT_ID } : {}),
    },
  },
  android: {
    ...config.android,
    ...(process.env.GOOGLE_SERVICES_FILE ? { googleServicesFile: process.env.GOOGLE_SERVICES_FILE } : {}),
  },
});
