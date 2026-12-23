import { Stack, type ErrorBoundaryProps } from "expo-router";
import { SQLiteProvider } from "expo-sqlite";
import { Suspense } from "react";
import { View, Text, Button } from 'react-native';

import {
  BUNDLE_ASSET,
  BUNDLE_DB_NAME,
  UNSUPPORTED_FORMAT_ERROR,
  initBundle,
} from "@/db/bundle";

export function ErrorBoundary({ error, retry }: ErrorBoundaryProps) {
  if (error.name === UNSUPPORTED_FORMAT_ERROR) {
    return <Text>Please update the app to play today's puzzle.</Text>;
  }
  return (
    <View style={{ flex: 1, justifyContent: 'center', alignItems: 'center' }}>
        <Text>Something went wrong ({error.message})</Text>
        <Text>Please restart the app and try again.</Text>
    </View>
  );
}

export default function RootLayout() {
  return (
    <Suspense fallback={<Text>Preparing puzzles…</Text>}>
      <SQLiteProvider
        databaseName={BUNDLE_DB_NAME}
        assetSource={{ assetId: BUNDLE_ASSET }}
        onInit={initBundle}
        useSuspense
      >
        <Stack />
      </SQLiteProvider>
    </Suspense>
  );
}
