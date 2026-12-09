import dev.aragos.aor.ScoreView;
import dev.aragos.aor.training.Competitor;
import dev.aragos.aor.training.TrainingConfiguration;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.List;
import java.util.concurrent.Executors;
import java.util.concurrent.Future;

/** Fresh four-player deals using the November 29 study's simulator and policy choices. */
class HistoricalControl {
    private static String world(
        int index, List<TrainingConfiguration> setups, List<Competitor> policies
    ) throws Exception {
        var config = setups.get(index % setups.size());
        int focal = (index + index / setups.size()) % 4;
        int seed = 1620600000 + index;
        var row = new StringBuilder();
        for (int arm = 0; arm < 4; arm++) {
            var end = Adoption.run(config, seed, -1, arm, policies, false, focal);
            var scores = end.scores();
            long winners = scores.stream().filter(ScoreView::getWinner).count();
            double share = scores.get(focal).getWinner() ? 1.0 / winners : 0.0;
            row.append(String.join(",",
                Integer.toString(index), Integer.toString(seed), Integer.toString(focal),
                config.getRules().getMap().toString(), Integer.toString(arm),
                Double.toString(share), Integer.toString(end.changedBids()),
                Integer.toString(end.buys())
            )).append('\n');
        }
        return row.toString();
    }

    public static void main(String[] args) throws Exception {
        var bundle = Path.of(args[0]);
        var policies = List.of(Pilot.player(bundle, 4, false), Pilot.player(bundle, 4, true));
        var setups = Pilot.setups(4, 5);
        try (var executor = Executors.newFixedThreadPool(2)) {
            var results = new ArrayList<Future<String>>();
            for (int i = 0; i < 256; i++) {
                int index = i;
                results.add(executor.submit(() -> world(index, setups, policies)));
            }
            System.out.println("index,seed,focal,map,arm,winShare,changedBids,tableCashCards");
            for (var result : results) {
                System.out.print(result.get());
            }
        }
    }
}
