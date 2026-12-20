import { Component } from '@angular/core';
import { LiveLogComponent } from './combat-log/live-log.component';

@Component({
  imports: [LiveLogComponent],
  selector: 'app-root',
  styleUrl: './app.css',
  templateUrl: './app.html',
})
export class App {}
