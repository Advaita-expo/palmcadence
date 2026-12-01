using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Globalization;
using System.Linq;
using System.Speech.Recognition;
using System.Speech.Synthesis;
using System.Text;
using System.Threading;

internal static class SpeechListener
{
    private static readonly object OutputLock = new object();

    internal static RecognizerInfo EnglishRecognizer()
    {
        return SpeechRecognitionEngine.InstalledRecognizers()
            .Where(info => info.Culture.TwoLetterISOLanguageName == "en")
            .OrderByDescending(info => info.Culture.Name == CultureInfo.CurrentCulture.Name)
            .FirstOrDefault();
    }

    internal static Grammar CommandGrammar(string[] phrases, CultureInfo culture)
    {
        var builder = new GrammarBuilder { Culture = culture };
        builder.Append(new GrammarBuilder(new Choices("jarvis", "hey jarvis")), 0, 1);
        builder.Append(new Choices(phrases));
        builder.Append(new GrammarBuilder("please"), 0, 1);
        return new Grammar(builder);
    }

    private static Grammar SearchGrammar(CultureInfo culture)
    {
        var builder = new GrammarBuilder { Culture = culture };
        builder.Append(new GrammarBuilder(new Choices("jarvis", "hey jarvis")), 0, 1);
        builder.Append(new Choices("search google for", "google search for", "search for"));
        builder.AppendDictation();
        return new Grammar(builder) { Name = "google-search" };
    }

    private static void SpeakReply(SpeechRecognitionEngine recognizer, ManualResetEvent completed, string text, bool quiet)
    {
        completed.Reset();
        recognizer.RecognizeAsyncCancel();
        if (!completed.WaitOne(2000))
        {
            Write("error", "Voice could not resume after pausing for a reply.");
            return;
        }
        Write("speaking");
        try
        {
            using (var speaker = CreateSpeaker(quiet))
                speaker.Speak(text);
        }
        catch (Exception error)
        {
            Write("speech-error", error.Message);
        }
        finally
        {
            if (!quiet)
                Thread.Sleep(120);
            recognizer.SetInputToNull();
            recognizer.SetInputToDefaultAudioDevice();
            completed.Reset();
            recognizer.RecognizeAsync(RecognizeMode.Multiple);
            Write("resumed");
        }
    }

    private static SpeechSynthesizer CreateSpeaker(bool quiet)
    {
        var speaker = new SpeechSynthesizer();
        try
        {
            if (quiet)
                speaker.SetOutputToNull();
            else
                speaker.SetOutputToDefaultAudioDevice();
            try
            {
                speaker.SelectVoiceByHints(VoiceGender.Male, VoiceAge.Adult, 0, CultureInfo.GetCultureInfo("en-IN"));
                if (speaker.Voice.Culture.TwoLetterISOLanguageName != "en")
                    speaker.SelectVoiceByHints(VoiceGender.Male, VoiceAge.Adult, 0, CultureInfo.GetCultureInfo("en-US"));
            }
            catch (InvalidOperationException) { }
            speaker.Rate = 0;
            return speaker;
        }
        catch
        {
            speaker.Dispose();
            throw;
        }
    }

    private static int SpeakLines(bool quiet)
    {
        using (var speaker = CreateSpeaker(quiet))
        {
            string text;
            while ((text = Console.ReadLine()) != null)
            {
                try
                {
                    speaker.Speak(text);
                    Write("said");
                }
                catch (Exception error)
                {
                    Write("speech-error", error.Message);
                }
            }
        }
        return 0;
    }

    private static void Write(string kind, string message = "")
    {
        lock (OutputLock)
        {
            Console.WriteLine(kind + "\t" + message.Replace('\r', ' ').Replace('\n', ' ').Replace('\t', ' '));
            Console.Out.Flush();
        }
    }

    private static int ListApps()
    {
        dynamic shell = Activator.CreateInstance(Type.GetTypeFromProgID("Shell.Application", true));
        dynamic folder = shell.NameSpace("shell:::{4234d49b-0245-4df3-b780-3893943456e1}");
        if (folder == null)
            return 1;
        foreach (dynamic item in folder.Items())
        {
            string name = item.Name;
            string id = item.Path;
            if (!string.IsNullOrEmpty(name) && !string.IsNullOrEmpty(id))
                Console.WriteLine("app\t" + name.Replace('\t', ' ') + "\t" + id.Replace('\t', ' '));
        }
        return 0;
    }

    private static string[] ReadPhrases()
    {
        var phrases = new List<string>();
        string text;
        while (!String.IsNullOrEmpty(text = Console.ReadLine()))
            phrases.Add(text);
        return phrases.ToArray();
    }

    [STAThread]
    private static int Main(string[] arguments)
    {
        Console.InputEncoding = new UTF8Encoding(false);
        Console.OutputEncoding = new UTF8Encoding(false);
        try
        {
            if (arguments.Length == 1 && arguments[0] == "--catalog")
                return ListApps();
            if (arguments.Length >= 1 && arguments[0] == "--speak-only")
                return SpeakLines(arguments.Contains("--quiet-replies"));

            string[] phrases = ReadPhrases();
            if (phrases.Length == 0)
                return 0;

            var info = EnglishRecognizer();
            if (info == null)
                throw new InvalidOperationException("Install an English speech language in Windows to use voice commands.");

            bool fromFile = arguments.Length == 2 && arguments[0] == "--wave";
            using (var recognizer = new SpeechRecognitionEngine(info))
            using (var completed = new ManualResetEvent(false))
            {
                recognizer.LoadGrammar(CommandGrammar(phrases, info.Culture));
                recognizer.LoadGrammar(SearchGrammar(info.Culture));
                var meter = Stopwatch.StartNew();
                long lastLevel = -120;
                recognizer.AudioLevelUpdated += (sender, args) =>
                {
                    if (meter.ElapsedMilliseconds - lastLevel >= 120)
                    {
                        lastLevel = meter.ElapsedMilliseconds;
                        Write("level", args.AudioLevel.ToString(CultureInfo.InvariantCulture));
                    }
                };
                recognizer.SpeechRecognized += (sender, args) =>
                {
                    string kind = args.Result.Grammar.Name == "google-search" ? "search" : "heard";
                    Write(kind, args.Result.Confidence.ToString("F4", CultureInfo.InvariantCulture) + " " + args.Result.Text);
                };
                recognizer.SpeechRecognitionRejected += (sender, args) => Write("rejected");
                recognizer.RecognizerUpdateReached += (sender, args) =>
                {
                    var additional = args.UserToken as string[];
                    if (additional == null || additional.Length == 0)
                        return;
                    try
                    {
                        recognizer.LoadGrammar(CommandGrammar(additional, info.Culture));
                        Write("catalog-ready");
                    }
                    catch (Exception error)
                    {
                        Write("catalog-error", error.Message);
                    }
                };
                recognizer.RecognizeCompleted += (sender, args) =>
                {
                    if (!args.Cancelled && args.Error != null)
                        Write("error", args.Error.Message);
                    else if (!args.Cancelled && fromFile)
                        Write("done");
                    completed.Set();
                };
                recognizer.EndSilenceTimeout = TimeSpan.FromMilliseconds(350);
                if (fromFile)
                    recognizer.SetInputToWaveFile(arguments[1]);
                else
                    recognizer.SetInputToDefaultAudioDevice();
                recognizer.RecognizeAsync(RecognizeMode.Multiple);
                Write("ready");
                if (fromFile)
                {
                    if (!completed.WaitOne(15000))
                        throw new TimeoutException("The speech sample did not finish.");
                }
                else
                {
                    string command;
                    while ((command = Console.ReadLine()) != null)
                    {
                        if (command == "extend")
                            recognizer.RequestRecognizerUpdate(ReadPhrases());
                        else if (command.StartsWith("say ", StringComparison.Ordinal))
                            SpeakReply(recognizer, completed, command.Substring(4), arguments.Contains("--quiet-replies"));
                    }
                    recognizer.RecognizeAsyncCancel();
                    completed.WaitOne(1000);
                }
            }
            return 0;
        }
        catch (Exception error)
        {
            Write("error", error.Message);
            return 1;
        }
    }
}
