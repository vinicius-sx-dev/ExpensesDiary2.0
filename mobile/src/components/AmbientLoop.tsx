import React, { useEffect, useState } from "react";
import {
  AccessibilityInfo,
  AppState,
  Image,
  StyleSheet,
  View,
} from "react-native";
import { useEvent } from "expo";
import { VideoView, useVideoPlayer } from "expo-video";
import { Button, Sheet } from "./ui";

const media = {
  goals: {
    video: require("../../assets/ambient/goals.mp4"),
    poster: require("../../assets/ambient/goals.jpg"),
  },
  imports: {
    video: require("../../assets/ambient/imports.mp4"),
    poster: require("../../assets/ambient/imports.jpg"),
  },
  recipes: {
    video: require("../../assets/ambient/recipes.mp4"),
    poster: require("../../assets/ambient/recipes.jpg"),
  },
};

function Player({ scene }: { scene: keyof typeof media }) {
  const player = useVideoPlayer(media[scene].video, (instance) => {
    instance.loop = true;
    instance.muted = true;
  });
  const { status } = useEvent(player, "statusChange", {
    status: player.status,
  });
  const [active, setActive] = useState(AppState.currentState === "active");
  const [paused, setPaused] = useState(false);
  const [reduced, setReduced] = useState(true);

  useEffect(() => {
    let mounted = true;
    void AccessibilityInfo.isReduceMotionEnabled()
      .then((value) => {
        if (mounted) setReduced(value);
      })
      .catch(() => {});
    const motion = AccessibilityInfo.addEventListener(
      "reduceMotionChanged",
      setReduced,
    );
    const state = AppState.addEventListener("change", (value) =>
      setActive(value === "active"),
    );
    return () => {
      mounted = false;
      motion.remove();
      state.remove();
    };
  }, []);

  const ready = status === "readyToPlay";
  const show = ready && !reduced;
  useEffect(() => {
    if (show && active && !paused) player.play();
    else player.pause();
  }, [active, paused, player, show]);

  return (
    <>
      <View
        style={mediaStyles.frame}
        accessible={false}
        accessibilityElementsHidden
        importantForAccessibility="no-hide-descendants"
      >
        <Image
          source={media[scene].poster}
          style={StyleSheet.absoluteFill}
          resizeMode="cover"
        />
        <VideoView
          player={player}
          style={[StyleSheet.absoluteFill, { opacity: show ? 1 : 0 }]}
          surfaceType="textureView"
          nativeControls={false}
          contentFit="cover"
        />
      </View>
      {show ? (
        <Button
          label={paused ? "Reproduzir" : "Pausar"}
          secondary
          onPress={() => setPaused(!paused)}
        />
      ) : null}
    </>
  );
}

export function AmbientLoop({ scene }: { scene: keyof typeof media }) {
  const [open, setOpen] = useState(false);
  return (
    <>
      <Button label="Ver animação" secondary onPress={() => setOpen(true)} />
      {open ? (
        <Sheet title="Ilustração" onClose={() => setOpen(false)}>
          <Player scene={scene} />
        </Sheet>
      ) : null}
    </>
  );
}

const mediaStyles = StyleSheet.create({
  frame: {
    aspectRatio: 854 / 480,
    borderRadius: 16,
    overflow: "hidden",
    width: "100%",
  },
});
