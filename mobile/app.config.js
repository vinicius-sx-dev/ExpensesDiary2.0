const isWindows = process.platform === "win32";
// Drawing over other apps is only for the developer menu. Never ask it from users.
const forUsers = ["preview", "production"].includes(process.env.EAS_BUILD_PROFILE);

module.exports = ({ config }) => ({
  ...config,
  plugins: [
    ...(config.plugins ?? []),
    ["expo-notifications", { icon: "./assets/icon/notification.png", color: "#236746" }],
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
    blockedPermissions: [
      ...(config.android?.blockedPermissions ?? []),
      ...(forUsers ? ["android.permission.SYSTEM_ALERT_WINDOW"] : []),
    ],
    ...(process.env.GOOGLE_SERVICES_FILE ? { googleServicesFile: process.env.GOOGLE_SERVICES_FILE } : {}),
  },
});
