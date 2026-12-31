import { billDates, cosponsorLine, outdatedSummaryNote, sponsorText } from '@politmus/core/billProfile'
import type { VoteChamber } from '@politmus/core/types'
import { tallyRollCall } from '@politmus/core/voteContext'
import { useAuth } from '@clerk/expo'
import { router, Stack, useLocalSearchParams } from 'expo-router'
import { ScrollView, Text, View } from 'react-native'

import {
  AiClassification,
  BillContext,
  BillTags,
  ChamberDivergence,
  CrsSummary,
  Debate,
  RollCalls,
} from '@/components/profile/BillSections'
import { SectionHeading, ShareButton } from '@/components/profile/parts'
import VoteTally from '@/components/profile/VoteTally'
import { BillDetailSkeleton } from '@/components/Skeleton'
import { profileShareUrl } from '@/lib/links'
import { pageMetadata } from '@/lib/metadata'
import { useBill } from '@/lib/queries'

export function generateMetadata() {
  return pageMetadata('/bill/[id]')
}

// The bill profile; native counterpart of the web BillDrawer.
export default function BillScreen() {
  const { id } = useLocalSearchParams<{ id: string }>()
  const { isSignedIn } = useAuth()
  const bill = useBill(id)
  const view = bill.data
  const sponsor = view ? sponsorText(view) : null
  const dates = view ? billDates(view) : null
  const outdated = view ? outdatedSummaryNote(view) : null
  const cosponsors = view ? cosponsorLine(view) : null

  const showVoters = (chamber: VoteChamber, party: string) =>
    router.push({ pathname: '/bill/[id]/voters', params: { id, chamber, party } })

  return (
    <>
      <Stack.Screen
        options={{
          headerShown: true,
          title: id,
          headerBackTitle: 'Back',
          headerRight: () => <ShareButton url={profileShareUrl('bill', id)} title={view?.title ?? id} />,
        }}
      />
      <ScrollView className="flex-1 bg-slate-900" contentInsetAdjustmentBehavior="automatic" contentContainerClassName="w-full md:max-w-[960px] md:self-center gap-6 px-5 py-5">
        {!view ? (
          bill.isError ? (
            <Text className="font-sans text-sm text-red-400">{bill.error.message}</Text>
          ) : (
            <BillDetailSkeleton />
          )
        ) : (
          <>
            <View className="border-b border-slate-800 pb-5">
              <Text accessibilityRole="header" className="text-xl font-display-semibold leading-snug text-slate-100">
                {view.title || 'Untitled bill'}
              </Text>
              <BillTags bill={view} />
              <Text className={`font-sans mt-2 text-xs ${sponsor?.name ? 'text-slate-400' : 'text-slate-500'}`}>
                {sponsor?.name ?? 'No sponsor listed'}
                {sponsor?.notInRoster ? <Text className="text-slate-500"> (not in roster)</Text> : null}
              </Text>
              {cosponsors ? <Text className="font-sans mt-1 text-xs text-slate-400">{cosponsors}</Text> : null}
              {dates ? (
                <View className="mt-3 flex-row flex-wrap gap-x-4 gap-y-1">
                  {dates.introduced ? (
                    <Text className="font-sans text-xs text-slate-500">
                      Introduced <Text className="text-slate-300">{dates.introduced}</Text>
                    </Text>
                  ) : null}
                  {dates.voted ? (
                    <Text className="font-sans text-xs text-slate-500">
                      Voted <Text className="text-slate-300">{dates.voted}</Text>
                    </Text>
                  ) : null}
                  {dates.velocity ? (
                    <Text accessibilityLabel={dates.velocity.description} className="font-sans text-xs text-slate-300">
                      {dates.velocity.text}
                    </Text>
                  ) : null}
                  {dates.latestAction ? (
                    <Text className="font-sans w-full text-xs text-slate-500">
                      Latest action <Text className="text-slate-300">{dates.latestAction}</Text>
                    </Text>
                  ) : null}
                </View>
              ) : null}
            </View>

            <View>
              <VoteTally
                summary={view.votes_summary}
                byParty={view.votes_by_party}
                rollCalls={{ house: tallyRollCall(view, 'house'), senate: tallyRollCall(view, 'senate') }}
                onPartyPress={showVoters}
              />
              <ChamberDivergence bill={view} />
            </View>
            <RollCalls rollCalls={view.roll_calls} />
            {isSignedIn ? (
              <>
                <Debate debate={view.debate} />
                <AiClassification metadata={view.classification_metadata} model={view.classification_model} />
              </>
            ) : null}
            <BillContext bill={view} />
            <View>
              <SectionHeading>CRS summary</SectionHeading>
              {outdated ? (
                <Text className="font-sans mt-3 rounded-lg border border-amber-600/40 bg-amber-950/20 p-3 text-xs text-amber-100">
                  <Text className="font-sans-bold">{outdated.label}</Text> {outdated.text}
                </Text>
              ) : null}
              {view.summary ? (
                <CrsSummary text={view.summary} />
              ) : (
                <Text className="font-sans mt-3 text-sm text-slate-400">No CRS summary has been ingested for this bill.</Text>
              )}
            </View>
          </>
        )}
      </ScrollView>
    </>
  )
}
