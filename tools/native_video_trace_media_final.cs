/* Local-only synthetic diagnostic wrapper. Forward original stdin to the exact
 * installed ffmpeg/ffprobe and return stdout unchanged, recording bytes before
 * forwarding. No requests to a network, no production invocation.
 */
using System;
using System.IO;
using System.Diagnostics;
using System.Security.Cryptography;
using System.Threading;
class TraceMedia {
  static string Hash(byte[] b) { using (var h=SHA256.Create()) return BitConverter.ToString(h.ComputeHash(b)).Replace("-","").ToLowerInvariant(); }
  static string Quote(string s) {
    if(s.IndexOfAny(new[]{' ','\t','"'})<0) return s;
    return "\""+s.Replace("\"","\\\"")+"\"";
  }
  static int Main(string[] args) {
    string name=Path.GetFileNameWithoutExtension(System.Reflection.Assembly.GetExecutingAssembly().Location);
    string exe=Environment.GetEnvironmentVariable(name=="ffmpeg"?"CHOMP_TRACE_REAL_FFMPEG":"CHOMP_TRACE_REAL_FFPROBE");
    string folder=Environment.GetEnvironmentVariable("CHOMP_TRACE_DIR");
    if (String.IsNullOrEmpty(exe)||String.IsNullOrEmpty(folder)) return 125;
    byte[] input;
    using(var m=new MemoryStream()){Console.OpenStandardInput().CopyTo(m);input=m.ToArray();}
    if(input.Length==0 || input.Length>1000000) return 126;
    var q=Array.ConvertAll(args, Quote);
    var psi=new ProcessStartInfo(exe,String.Join(" ",q)){
      UseShellExecute=false,CreateNoWindow=true,WorkingDirectory=folder,
      RedirectStandardInput=true,RedirectStandardOutput=true,RedirectStandardError=true};
    var p=Process.Start(psi);
    byte[] output; string errors="";
    var errThread=new Thread(()=>{errors=p.StandardError.ReadToEnd();});errThread.Start();
    var inputThread=new Thread(()=>{try{p.StandardInput.BaseStream.Write(input,0,input.Length);p.StandardInput.Close();}catch(IOException){}});inputThread.Start();
    using(var m=new MemoryStream()){p.StandardOutput.BaseStream.CopyTo(m);output=m.ToArray();}
    inputThread.Join();errThread.Join();p.WaitForExit();
    string prefix=Path.Combine(folder,Hash(input)+"-"+name+"-"+Process.GetCurrentProcess().Id);
    File.WriteAllBytes(prefix+".stdout",output);
    File.WriteAllText(prefix+".txt",String.Join("\n",args)+"\nexit="+p.ExitCode+"\nstdout_sha256="+Hash(output)+"\ninput_sha256="+Hash(input)+"\n"+errors);
    using(var stdout=Console.OpenStandardOutput()){stdout.Write(output,0,output.Length);stdout.Flush();}
    return p.ExitCode;
  }
}

