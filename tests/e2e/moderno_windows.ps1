# Janela de teste em WPF: é ela que desenha os campos, e o Windows não conhece cada um deles.
# Uso: powershell -STA -File moderno_windows.ps1
Add-Type -AssemblyName PresentationFramework
$janela = [Windows.Markup.XamlReader]::Parse(@'
<Window xmlns="http://schemas.microsoft.com/winfx/2006/xaml/presentation" xmlns:x="http://schemas.microsoft.com/winfx/2006/xaml"
        Title="Cadastro Moderno" Width="460" Height="380" Left="700" Top="80">
  <StackPanel Margin="12">
    <TextBox Name="Nome" AutomationProperties.Name="Nome" Margin="4"/>
    <TextBox Name="Fixo" AutomationProperties.Name="Fixo" Text="fica assim" IsReadOnly="True" Margin="4"/>
    <TextBox Name="Travado" AutomationProperties.Name="Travado" IsEnabled="False" Margin="4"/>
    <PasswordBox Name="Chave" AutomationProperties.Name="Chave" Margin="4"/>
    <CheckBox Name="Urgente" Content="Urgente" Margin="4"/>
    <CheckBox Name="Talvez" Content="Talvez" IsThreeState="True" IsChecked="{x:Null}" Margin="4"/>
    <TextBlock Name="Aviso" Text="nada" Margin="4"/>
  </StackPanel>
</Window>
'@)
$aviso = $janela.FindName('Aviso')
$janela.FindName('Nome').Add_TextChanged({ $aviso.Text = 'escreveram: ' + $janela.FindName('Nome').Text })
$janela.FindName('Urgente').Add_Checked({ $aviso.Text = 'marcaram' })
[void]$janela.ShowDialog()
